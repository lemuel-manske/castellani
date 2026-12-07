import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb import outbox
from application.capture.ports.clock import Clock
from domain.capture.outbox import OutboxStore


@pytest.fixture
def outbox_repository(
    dynamodb: DynamoDBClient,
    clock: Clock,
) -> OutboxStore:
    return outbox.DynamoDBOutbox(
        dynamodb,
        clock=clock,
    )
