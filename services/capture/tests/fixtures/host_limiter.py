import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock

from adapters.persistence.dynamodb.host_limiter import DynamoDBHostRateLimiter
from ports.capture import HostRateLimiter


class AdvancingSleeper:
    def __init__(self, clock: SimpleClock) -> None:
        self.clock = clock

        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)

        self.clock.advance(delay)


@pytest.fixture
def host_sleeper(clock: SimpleClock) -> AdvancingSleeper:
    return AdvancingSleeper(clock)


@pytest.fixture
def host_limiter(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
    host_sleeper: AdvancingSleeper,
) -> HostRateLimiter:
    return DynamoDBHostRateLimiter(
        dynamodb,
        interval_seconds=1.0,
        clock=clock,
        sleeper=host_sleeper,
    )
