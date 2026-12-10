import asyncio

from domain.capture import (
    CrawlFinalizer,
    CrawlManifestStore,
)

DEFAULT_POLL_INTERVAL = 0.5


class PendingManifestRecover:
    """Recovers finalization that was not committed by a page-task worker."""

    def __init__(
        self,
        store: CrawlManifestStore,
        finalizer: CrawlFinalizer,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
    ) -> None:
        self.store = store
        self.finalizer = finalizer

        self.poll_interval = poll_interval

    async def run(self) -> None:
        while True:
            try:
                archive_ids = await self.store.pending()

                c = 0

                for archive_id in archive_ids:
                    try:
                        await self.finalizer(archive_id)
                    except Exception:
                        continue

                    c += 1

                finalized = c > 0
            except asyncio.CancelledError:
                raise
            except Exception:
                finalized = False

            if not finalized:
                await asyncio.sleep(self.poll_interval)
