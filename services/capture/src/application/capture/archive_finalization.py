import asyncio

from domain.capture import (
    ArchiveID,
    ArchiveStore,
    CrawlFinalizer,
    CrawlManifestStore,
    ManifestFinalizationCommand,
    WACZStore,
)

DEFAULT_POLL_INTERVAL = 0.5


class ArchiveManifestFinalizer(CrawlFinalizer):
    """Writes the immutable crawl manifest and commits its finalization."""

    def __init__(
        self,
        store: CrawlManifestStore,
        archives: ArchiveStore,
        artifacts: WACZStore,
    ) -> None:
        self.store = store
        self.archives = archives
        self.artifacts = artifacts

    async def __call__(self, archive_id: ArchiveID) -> None:
        source = await self.store.get(archive_id)

        if source is None:
            return

        artifact = await self.artifacts.get(
            archive_id,
        )

        await self.store.commit(
            ManifestFinalizationCommand(
                archive_id=archive_id,
                digest=artifact.wacz.digest,
                occurred_at=source.closed_at,
                captured_count=len(source.snapshot_ids),
                failed_count=len(source.failed_page_ids),
            )
        )

        archive = await self.archives.get(archive_id)
        if archive is None:
            raise RuntimeError(f"unknown archive: {archive_id}")

        await self.archives.save(archive.complete_crawl(source.id_))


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
