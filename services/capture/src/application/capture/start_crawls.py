import asyncio
from contextlib import aclosing

from application.capture.ports.messaging import StartCrawlConsumer
from domain.capture import (
    REASON_RETRIES_EXHAUSTED,
    ArchiveID,
    CrawlStarter,
    StartCrawlCommand,
)

from .types import Processor


class StartCrawlProcessor(Processor):
    def __init__(
        self,
        consumer: StartCrawlConsumer,
        starter: CrawlStarter,
    ) -> None:
        self.consumer = consumer
        self.starter = starter

    async def run(self, ready: asyncio.Event | None = None) -> None:
        async with aclosing(self.consumer.messages(ready=ready)) as messages:
            async for message in messages:
                if message.retry_exhausted:
                    await message.dead_letter(REASON_RETRIES_EXHAUSTED)

                    continue

                assert message.correlation_id

                archive_id: ArchiveID = message.correlation_id

                crawl = StartCrawlCommand(
                    archive_id=archive_id,
                    seed_url=message.seed_url,
                    max_depth=message.max_depth,
                    max_pages=message.max_pages,
                    collection_id=message.collection_id,
                    allowed_origins=message.allowed_origins,
                )

                try:
                    await self.starter(crawl)
                except Exception:
                    await message.reject()

                    continue

                await message.ack()
