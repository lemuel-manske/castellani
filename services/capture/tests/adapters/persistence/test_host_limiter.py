import asyncio

import pytest
from fixtures.host_limiter import AdvancingSleeper
from support.clock import SimpleClock

from ports.capture import HostRateLimiter

pytestmark = pytest.mark.integration

URL = "https://example.org/page"
OTHER_URL = "https://other.example/page"


async def test_first_page_capture_for_a_host_starts_immediately(
    host_limiter: HostRateLimiter,
    host_sleeper: AdvancingSleeper,
) -> None:
    await host_limiter.wait(URL, "attempt-1")

    assert host_sleeper.delays == []


async def test_next_page_capture_for_the_same_host_waits(
    host_limiter: HostRateLimiter,
    host_sleeper: AdvancingSleeper,
) -> None:
    await host_limiter.wait(URL, "attempt-1")
    await host_limiter.wait(URL, "attempt-2")

    assert host_sleeper.delays == [1.0]


async def test_page_capture_after_an_idle_period_starts_immediately(
    host_limiter: HostRateLimiter,
    host_sleeper: AdvancingSleeper,
    clock: SimpleClock,
) -> None:
    await host_limiter.wait(URL, "attempt-1")

    clock.advance(2.0)

    await host_limiter.wait(URL, "attempt-2")

    assert host_sleeper.delays == []


async def test_page_captures_for_different_hosts_do_not_wait(
    host_limiter: HostRateLimiter,
    host_sleeper: AdvancingSleeper,
) -> None:
    await host_limiter.wait(URL, "attempt-1")
    await host_limiter.wait(OTHER_URL, "attempt-2")

    assert host_sleeper.delays == []


async def test_concurrent_attempts_reserve_distinct_slots(
    host_limiter: HostRateLimiter,
    host_sleeper: AdvancingSleeper,
) -> None:
    await asyncio.gather(
        host_limiter.wait(URL, "attempt-1"),
        host_limiter.wait(URL, "attempt-2"),
    )

    assert host_sleeper.delays == [1.0]
