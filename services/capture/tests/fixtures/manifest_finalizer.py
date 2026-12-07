from typing import TYPE_CHECKING

import pytest

from adapters.artifacts.s3 import S3ManifestArtifacts
from adapters.persistence.dynamodb.finalize import DynamoDBArchiveFinalizationRepository
from application.capture.archive_finalization import ArchiveManifestFinalizer
from application.capture.ports.clock import Clock
from application.capture.ports.runtime import CrawlFinalizer
from domain.capture.manifest import ManifestArtifactsStore, ManifestRepositoryStore

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient
    from mypy_boto3_s3.client import S3Client


@pytest.fixture
def finalization_repository(
    dynamodb: DynamoDBClient,
    clock: Clock,
) -> ManifestRepositoryStore:
    return DynamoDBArchiveFinalizationRepository(dynamodb, clock=clock)


@pytest.fixture
def manifest_artifacts(
    s3: S3Client,
) -> ManifestArtifactsStore:
    return S3ManifestArtifacts(s3)


@pytest.fixture
def manifest_finalizer(
    finalization_repository: ManifestRepositoryStore,
    manifest_artifacts: ManifestArtifactsStore,
) -> CrawlFinalizer:
    return ArchiveManifestFinalizer(
        repository=finalization_repository,
        artifacts=manifest_artifacts,
    )
