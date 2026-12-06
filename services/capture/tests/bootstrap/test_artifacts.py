from collections.abc import AsyncIterator
from pathlib import Path
from typing import cast

import pytest
from dishka import AsyncContainer
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3 import (
    S3AttemptStore,
    S3DecisionArtifacts,
    S3ManifestArtifacts,
    S3PackageArtifacts,
    S3WACZArtifacts,
)
from bootstrap import create_container
from capture.settings import CaptureSettings
from ports.artifacts import (
    AttemptStore,
    DecisionArtifacts,
    ManifestArtifacts,
    PackageArtifacts,
    WACZArtifacts,
)

type S3Adapter = (
    S3AttemptStore
    | S3DecisionArtifacts
    | S3ManifestArtifacts
    | S3PackageArtifacts
    | S3WACZArtifacts
)


@pytest.fixture
async def container(tmp_path: Path) -> AsyncIterator[AsyncContainer]:
    container = create_container(
        CaptureSettings(
            aws_region="us-east-1",
            aws_access_key_id="capture",
            aws_secret_access_key="capture",
            dynamodb_endpoint_url="http://localhost:8000",
            rabbitmq_url="amqp://capture:password@localhost/",
            s3_endpoint_url="http://localhost:9000",
            artifact_directory=tmp_path,
        ),
    )

    try:
        yield container
    finally:
        await container.close()


async def test_client_uses_s3_settings(container: AsyncContainer) -> None:
    client = await container.get(S3Client)

    assert (
        client.meta.service_model.service_name,
        client.meta.region_name,
        client.meta.endpoint_url,
    ) == (
        "s3",
        "us-east-1",
        "http://localhost:9000",
    )


async def test_client_is_shared(container: AsyncContainer) -> None:
    first = await container.get(S3Client)
    second = await container.get(S3Client)

    assert first is second


@pytest.mark.parametrize(
    ("port", "adapter"),
    [
        (AttemptStore, S3AttemptStore),
        (DecisionArtifacts, S3DecisionArtifacts),
        (ManifestArtifacts, S3ManifestArtifacts),
        (PackageArtifacts, S3PackageArtifacts),
        (WACZArtifacts, S3WACZArtifacts),
    ],
)
async def test_artifact_ports_share_client(
    container: AsyncContainer,
    port: type[object],
    adapter: type[S3Adapter],
) -> None:
    artifacts = cast(S3Adapter, await container.get(port))
    same_artifacts = await container.get(port)
    client = await container.get(S3Client)

    assert (type(artifacts), artifacts.client is client, artifacts is same_artifacts) == (
        adapter,
        True,
        True,
    )


async def test_attempt_store_uses_staging_directory(
    container: AsyncContainer,
    tmp_path: Path,
) -> None:
    artifacts = cast(S3AttemptStore, await container.get(AttemptStore))

    assert artifacts.staging_root == tmp_path


async def test_container_closes_client(
    container: AsyncContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = await container.get(S3Client)
    closed: list[S3Client] = []
    original_close = client.close

    def close() -> None:
        original_close()
        closed.append(client)

    monkeypatch.setattr(client, "close", close)

    await container.close()

    assert closed == [client]
