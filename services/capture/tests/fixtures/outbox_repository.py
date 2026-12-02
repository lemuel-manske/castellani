import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb import outbox
from ports.capture import OutboxRepository
from ports.clock import Clock


@pytest.fixture
def outbox_repository(
    dynamodb: DynamoDBClient,
    clock: Clock,
) -> OutboxRepository:
    return outbox.DynamoDBOutbox(
        dynamodb,
        clock=clock,
    )
