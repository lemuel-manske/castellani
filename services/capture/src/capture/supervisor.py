from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

ConsumerLoop = Callable[[asyncio.Event | None], Awaitable[None]]

DEFAULT_RESTART_DELAY_SECONDS = 1.0

logger = logging.getLogger(__name__)


class ConsumerSupervisor:
    """Runs a consumer loop and restarts it after an unexpected exit."""

    def __init__(
        self,
        name: str,
        consume: ConsumerLoop,
        restart_delay: float = DEFAULT_RESTART_DELAY_SECONDS,
    ) -> None:
        if restart_delay <= 0:
            raise ValueError("restart_delay must be positive")

        self.name = name
        self.consume = consume
        self.restart_delay = restart_delay

        self._stopping = asyncio.Event()

    async def run(self, ready: asyncio.Event | None = None) -> None:
        while not self._stopping.is_set():
            try:
                await self.consume(ready)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "consumer loop failed",
                    extra={"consumer": self.name},
                )
            else:
                if self._stopping.is_set():
                    break

                logger.error(
                    "consumer loop exited unexpectedly",
                    extra={"consumer": self.name},
                )

            await asyncio.sleep(self.restart_delay)

    def stop(self) -> None:
        self._stopping.set()
