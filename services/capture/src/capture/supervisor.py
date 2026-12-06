from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

ConsumerLoop = Callable[[asyncio.Event | None], Awaitable[None]]

DEFAULT_RESTART_DELAY_SECONDS = 1.0


class ConsumerSupervisor:
    """Runs a consumer loop and restarts it after an unexpected exit."""

    def __init__(
        self,
        name: str,
        consume_: ConsumerLoop,
        restart_delay: float = DEFAULT_RESTART_DELAY_SECONDS,
    ) -> None:
        if restart_delay <= 0:
            raise ValueError("restart_delay must be positive")

        self.name = name
        self.consume_ = consume_
        self.restart_delay = restart_delay

        self._stopping = asyncio.Event()

    async def run(self, ready: asyncio.Event | None = None) -> None:
        while not self._stopping.is_set():
            try:
                await self.consume_(ready)
            except asyncio.CancelledError:
                raise
            else:
                if self._stopping.is_set():
                    break

            await asyncio.sleep(self.restart_delay)

    def stop(self) -> None:
        self._stopping.set()
