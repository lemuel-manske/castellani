import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock, SimpleSleeper

from adapters.persistence.dynamodb.host_limiter import DynamoDBHostRateLimiter
from application.capture.ports.runtime import HostRateLimiter


@pytest.fixture
def host_limiter(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
    sleeper: SimpleSleeper,
) -> HostRateLimiter:
    return DynamoDBHostRateLimiter(
        dynamodb,
        interval_seconds=1.0,
        clock=clock,
        sleeper=sleeper,
    )
