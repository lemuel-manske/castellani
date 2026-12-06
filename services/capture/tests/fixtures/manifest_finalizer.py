import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3 import S3ManifestArtifacts
from adapters.persistence.dynamodb.finalize import DynamoDBArchiveFinalizationRepository
from application.capture.archive_finalization import ArchiveManifestFinalizer
from ports.capture import ArchiveFinalizationRepository, CrawlFinalizer
from ports.clock import Clock


@pytest.fixture
def finalization_repository(
    dynamodb: DynamoDBClient,
    clock: Clock,
) -> ArchiveFinalizationRepository:
    return DynamoDBArchiveFinalizationRepository(dynamodb, clock=clock)


@pytest.fixture
def manifest_finalizer(
    finalization_repository: ArchiveFinalizationRepository,
    s3: S3Client,
) -> CrawlFinalizer:
    return ArchiveManifestFinalizer(
        repository=finalization_repository,
        artifacts=S3ManifestArtifacts(s3),
    )
