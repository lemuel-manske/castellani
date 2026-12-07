import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.publication import DynamoDBArchivePublicationRepository
from application.capture.ports.clock import Clock
from domain.capture.package import ArchivePublicationStore


@pytest.fixture
def publication_repository(
    dynamodb: DynamoDBClient,
    clock: Clock,
) -> ArchivePublicationStore:
    return DynamoDBArchivePublicationRepository(dynamodb, clock=clock)
