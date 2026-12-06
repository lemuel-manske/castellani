from collections.abc import AsyncIterator
from pathlib import Path
from typing import cast

import pytest
from botocore.stub import Stubber
from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from mypy_boto3_dynamodb.client import DynamoDBClient

from application.capture.archive_finalization import (
    ArchiveManifestFinalizer,
    PendingManifestProcessor,
)
from application.capture.archive_preparation import ArchivePackager
from application.capture.archive_retrieval import ArchiveRetrieval
from application.capture.dead_letters import DeadLetterAccounting
from bootstrap import create_container
from capture.api.metadata import router as metadata_router
from capture.api.wacz import router as wacz_router
from capture.settings import CaptureSettings
from capture.worker.runner import ConcreteCaptureWorker
from ports.artifacts import AttemptStore, ManifestArtifacts, PackageArtifacts, WACZArtifacts
from ports.capture import (
    ArchiveCatalog,
    ArchiveFinalizationRepository,
    ArchivePublicationRepository,
    CaptureAllocator,
    CrawlFinalizer,
    DeadLetterLedger,
    HostRateLimiter,
    TaskRepository,
)
from ports.worker import CaptureRunner


@pytest.fixture
def settings(tmp_path: Path) -> CaptureSettings:
    return CaptureSettings(
        aws_region="us-east-1",
        aws_access_key_id="capture",
        aws_secret_access_key="capture",
        dynamodb_endpoint_url="http://localhost:8000",
        rabbitmq_url="amqp://capture:password@localhost/",
        s3_endpoint_url="http://localhost:9000",
        artifact_directory=tmp_path / "attempts",
        packages_directory=tmp_path / "packages",
        outbox_lease_duration=45,
        outbox_poll_interval=2,
        allow_private_networks=True,
    )


@pytest.fixture
async def container(settings: CaptureSettings) -> AsyncIterator[AsyncContainer]:
    container = create_container(settings)

    try:
        yield container
    finally:
        await container.close()


@pytest.mark.parametrize(
    "service",
    [
        ArchiveRetrieval,
        ArchivePackager,
        CrawlFinalizer,
        PendingManifestProcessor,
        DeadLetterAccounting,
        CaptureRunner,
    ],
)
async def test_application_services_are_shared(
    container: AsyncContainer,
    service: type[object],
) -> None:
    first = await container.get(service)
    second = await container.get(service)

    assert first is second


async def test_archive_retrieval_receives_ports(container: AsyncContainer) -> None:
    retrieval = await container.get(ArchiveRetrieval)

    assert (retrieval.catalog, retrieval.artifacts) == (
        await container.get(ArchiveCatalog),
        await container.get(WACZArtifacts),
    )


async def test_manifest_finalizer_receives_ports(container: AsyncContainer) -> None:
    finalizer = cast(ArchiveManifestFinalizer, await container.get(CrawlFinalizer))

    assert (finalizer.repository, finalizer.artifacts) == (
        await container.get(ArchiveFinalizationRepository),
        await container.get(ManifestArtifacts),
    )


async def test_pending_manifest_processor_shares_finalizer(
    container: AsyncContainer,
    settings: CaptureSettings,
) -> None:
    processor = await container.get(PendingManifestProcessor)

    assert (processor.repository, processor.finalizer, processor.poll_interval) == (
        await container.get(ArchiveFinalizationRepository),
        await container.get(CrawlFinalizer),
        settings.outbox_poll_interval,
    )


async def test_packager_receives_ports_and_settings(
    container: AsyncContainer,
    settings: CaptureSettings,
) -> None:
    packager = await container.get(ArchivePackager)

    assert (
        packager.repository,
        packager.artifacts,
        packager.manifests,
        packager.root,
        packager.lease_duration,
        packager.poll_interval,
    ) == (
        await container.get(ArchivePublicationRepository),
        await container.get(PackageArtifacts),
        await container.get(ManifestArtifacts),
        settings.packages_directory,
        settings.outbox_lease_duration,
        settings.outbox_poll_interval,
    )


async def test_dead_letter_accounting_receives_ports(container: AsyncContainer) -> None:
    accounting = await container.get(DeadLetterAccounting)

    assert (accounting.ledger, accounting.tasks) == (
        await container.get(DeadLetterLedger),
        await container.get(TaskRepository),
    )


async def test_worker_receives_ports_and_capture_limits(
    container: AsyncContainer,
    settings: CaptureSettings,
) -> None:
    worker = cast(ConcreteCaptureWorker, await container.get(CaptureRunner))

    assert (
        worker.task_repository,
        worker.capacity_allocator,
        worker.host_rate_limiter,
        worker.artifacts,
        worker.executor.limits.allow_private_networks,
    ) == (
        await container.get(TaskRepository),
        await container.get(CaptureAllocator),
        await container.get(HostRateLimiter),
        await container.get(AttemptStore),
        settings.allow_private_networks,
    )


@pytest.mark.parametrize(
    ("method", "path", "operation", "status"),
    [
        ("GET", "/archives/archive-1/pages", "query", 200),
        ("GET", "/archives/archive-1/snapshots/snapshot-1", "get_item", 404),
        ("GET", "/archives/archive-1/wacz", "get_item", 404),
        ("HEAD", "/archives/archive-1/wacz", "get_item", 404),
    ],
)
async def test_api_receives_archive_retrieval_from_dishka(
    container: AsyncContainer,
    method: str,
    path: str,
    operation: str,
    status: int,
) -> None:
    app = FastAPI()
    app.include_router(metadata_router)
    app.include_router(wacz_router)
    setup_dishka(container, app)

    client = await container.get(DynamoDBClient)

    with Stubber(client) as dynamodb:
        dynamodb.add_response(operation, {})

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://capture") as http:
            response = await http.request(method, path)

    assert response.status_code == status
