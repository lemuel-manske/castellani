from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from botocore.exceptions import ClientError

from ports.capture import HostRateLimiter
from ports.clock import Clock

from .error_handling import raise_unless_conditional_failure
from .queries.host_limits import read_host_limit, reserve_host_slot
from .values import number_from_item

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

Sleeper = Callable[[float], Awaitable[None]]

DEFAULT_INTERVAL_SECONDS = 1.0


class DynamoDBHostRateLimiter(HostRateLimiter):
    """Spaces page captures for one host across Capture replicas."""

    def __init__(
        self,
        client: DynamoDBClient,
        interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
        clock: Clock = time.time,
        sleeper: Sleeper = asyncio.sleep,
    ) -> None:
        if interval_seconds < 0:
            raise ValueError("interval_seconds must not be negative")

        self.client = client
        self.interval_seconds = interval_seconds
        self.clock = clock
        self.sleeper = sleeper

    async def wait(self, url: str, attempt_id: str) -> None:
        if not attempt_id:
            raise ValueError("attempt_id must not be empty")

        host = host_from_url(url)

        reserved_at = await asyncio.to_thread(self._reserve, host, attempt_id)

        delay = reserved_at - self.clock()

        if delay > 0:
            await self.sleeper(delay)

    def _reserve(self, host: str, attempt_id: str) -> float:
        while True:
            now = self.clock()
            item = read_host_limit(self.client, host)

            observed = number_from_item(item, "nextAllowedAt") if item else None

            reserved_at = now if observed is None or observed <= now else float(observed)
            next_allowed_at = reserved_at + self.interval_seconds

            try:
                reserve_host_slot(
                    self.client,
                    host,
                    attempt_id,
                    reserved_at,
                    next_allowed_at,
                    None if observed is None else float(observed),
                )
            except ClientError as error:
                raise_unless_conditional_failure(error)

                continue

            return reserved_at


def host_from_url(url: str) -> str:
    host = urlsplit(url).hostname

    if not host:
        raise ValueError("url must include a host")

    return host.lower()


__all__ = [
    "DynamoDBHostRateLimiter",
    "host_from_url",
]
