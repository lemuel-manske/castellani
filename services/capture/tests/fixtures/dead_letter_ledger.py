import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock

from adapters.persistence.dynamodb.dead_letters import DynamoDBDeadLetterLedger


@pytest.fixture
def dead_letter_ledger(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
) -> DynamoDBDeadLetterLedger:
    return DynamoDBDeadLetterLedger(dynamodb, clock=clock)
