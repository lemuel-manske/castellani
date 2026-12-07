import asyncio
from contextlib import aclosing

from application.capture.ports.messaging import PageTaskConsumer
from application.capture.ports.worker import CaptureRunner
from domain.capture.dead_letter import REASON_RETRIES_EXHAUSTED

from .types import Processor


class PageTaskProcessor(Processor):
    """Drives validated page-task deliveries through a capture runner."""

    def __init__(
        self,
        consumer: PageTaskConsumer,
        worker: CaptureRunner,
    ) -> None:
        self.consumer = consumer
        self.worker = worker

    async def run(self, ready: asyncio.Event | None = None) -> None:
        async with aclosing(self.consumer.messages(ready=ready)) as messages:
            async for message in messages:
                if message.retry_exhausted:
                    await message.dead_letter(REASON_RETRIES_EXHAUSTED)

                    continue

                try:
                    await self.worker(message.archive_id, message.url_key)
                except Exception:
                    await message.reject()

                    continue

                await message.ack()
