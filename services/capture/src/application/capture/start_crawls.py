import asyncio
from contextlib import aclosing

from application.capture.ports.messaging import StartCrawlConsumer
from domain.capture import (
    StartCrawl,
    is_supported_normalizer_version,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.dead_letter import (
    REASON_RETRIES_EXHAUSTED,
    REASON_UNSUPPORTED_VERSION,
)

from .types import Processor


class StartCrawlProcessor(Processor):
    """Drives validated StartCrawl deliveries through a crawl starter."""

    def __init__(
        self,
        consumer: StartCrawlConsumer,
        starter: CrawlStarterStore,
    ) -> None:
        self.consumer = consumer
        self.starter = starter

    async def run(self, ready: asyncio.Event | None = None) -> None:
        async with aclosing(self.consumer.messages(ready=ready)) as messages:
            async for message in messages:
                if message.retry_exhausted:
                    await message.dead_letter(REASON_RETRIES_EXHAUSTED)

                    continue

                if not is_supported_normalizer_version(message.normalizer_version):
                    await message.dead_letter(REASON_UNSUPPORTED_VERSION)

                    continue

                start = StartCrawl(
                    archive_id=message.archive_id,
                    seed_url=message.seed_url,
                    max_depth=message.max_depth,
                    max_pages=message.max_pages,
                    collection_id=message.collection_id,
                    allowed_origins=message.allowed_origins,
                    auth_generation=message.auth_generation,
                    normalizer_version=message.normalizer_version,
                )

                try:
                    await self.starter(start)
                except Exception:
                    await message.reject()

                    continue

                await message.ack()
