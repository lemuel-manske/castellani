import asyncio
from contextlib import aclosing

from application.capture.ports.messaging import StartCrawlConsumer
from domain.capture import (
    REASON_INVALID_MESSAGE,
    REASON_RETRIES_EXHAUSTED,
    Address,
    CrawlStarter,
    StartCrawlCommand,
)


class StartCrawlProcessor:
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

                if not message.archive_id or message.correlation_id != message.archive_id:
                    await message.dead_letter(REASON_INVALID_MESSAGE)

                    continue

                try:
                    address = Address.of(message.seed_url)
                except ValueError:
                    await message.dead_letter(REASON_INVALID_MESSAGE)

                    continue

                crawl = StartCrawlCommand(
                    archive_id=message.archive_id,
                    address=address,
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
