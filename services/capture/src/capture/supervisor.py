from __future__ import annotations

import asyncio
import logging

from application.capture.types import Processor

DEFAULT_RESTART_DELAY_SECONDS = 1.0

logger = logging.getLogger(__name__)


class ConsumerSupervisor:
    """Runs a consumer loop and restarts it after an unexpected exit."""

    def __init__(
        self,
        name: str,
        processor: Processor,
        restart_delay: float = DEFAULT_RESTART_DELAY_SECONDS,
    ) -> None:
        if restart_delay <= 0:
            raise ValueError("restart_delay must be positive")

        self.name = name
        self.restart_delay = restart_delay

        self.processor = processor

        self._stopping = asyncio.Event()
        self.ready = asyncio.Event()

    async def run(self, ready: asyncio.Event | None = None) -> None:
        if ready is not None:
            self.ready = ready

        while not self._stopping.is_set():
            try:
                await self.processor.run(self.ready)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("consumer loop failed", extra={"consumer": self.name})
            else:
                if self._stopping.is_set():
                    break

                logger.error("consumer loop exited unexpectedly", extra={"consumer": self.name})
            finally:
                self.ready.clear()

            try:
                await asyncio.wait_for(self._stopping.wait(), timeout=self.restart_delay)
            except TimeoutError:
                pass

    def stop(self) -> None:
        self._stopping.set()
