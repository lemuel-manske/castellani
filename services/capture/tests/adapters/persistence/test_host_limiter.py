import asyncio

import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock

from adapters.persistence.dynamodb.host_limiter import DynamoDBHostRateLimiter
from ports.capture import HostRateLimiter

pytestmark = pytest.mark.integration

URL = "https://example.org/page"
OTHER_URL = "https://other.example/page"


async def test_first_page_capture_for_a_host_starts_immediately(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
) -> None:
    sleeper = AdvancingSleeper(clock)
    limiter = host_limiter(dynamodb, clock, sleeper)

    await limiter.wait(URL, "attempt-1")

    assert sleeper.delays == []


async def test_next_page_capture_for_the_same_host_waits(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
) -> None:
    sleeper = AdvancingSleeper(clock)
    limiter = host_limiter(dynamodb, clock, sleeper)

    await limiter.wait(URL, "attempt-1")
    await limiter.wait(URL, "attempt-2")

    assert sleeper.delays == [1.0]


async def test_page_capture_after_an_idle_period_starts_immediately(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
) -> None:
    sleeper = AdvancingSleeper(clock)
    limiter = host_limiter(dynamodb, clock, sleeper)

    await limiter.wait(URL, "attempt-1")

    clock.advance(2.0)

    await limiter.wait(URL, "attempt-2")

    assert sleeper.delays == []


async def test_page_captures_for_different_hosts_do_not_wait(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
) -> None:
    sleeper = AdvancingSleeper(clock)
    limiter = host_limiter(dynamodb, clock, sleeper)

    await limiter.wait(URL, "attempt-1")
    await limiter.wait(OTHER_URL, "attempt-2")

    assert sleeper.delays == []


async def test_concurrent_attempts_reserve_distinct_slots(
    dynamodb: DynamoDBClient,
    clock: SimpleClock,
) -> None:
    sleeper = AdvancingSleeper(clock)
    limiter = host_limiter(dynamodb, clock, sleeper)

    await asyncio.gather(
        limiter.wait(URL, "attempt-1"),
        limiter.wait(URL, "attempt-2"),
    )

    assert sleeper.delays == [1.0]


class AdvancingSleeper:
    def __init__(self, clock: SimpleClock) -> None:
        self.clock = clock
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)

        self.clock.advance(delay)


def host_limiter(
    client: DynamoDBClient,
    clock: SimpleClock,
    sleeper: AdvancingSleeper,
) -> HostRateLimiter:
    return DynamoDBHostRateLimiter(
        client,
        interval_seconds=1.0,
        clock=clock,
        sleeper=sleeper,
    )
