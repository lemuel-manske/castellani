import asyncio

from domain.capture import (
    ARCHIVE_CRAWL_COMPLETED,
    ArchiveID,
    ArchiveStore,
    CrawlManifestStore,
    WACZArtifactFactory,
)

DEFAULT_POLL_INTERVAL = 0.5


class ArchivePreparer:
    """Prepares a WACZ for every archive whose crawl has completed."""

    def __init__(
        self,
        archives: ArchiveStore,
        manifests: CrawlManifestStore,
        factory: WACZArtifactFactory,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
    ) -> None:
        self.archives = archives
        self.manifests = manifests
        self.factory = factory
        self.poll_interval = poll_interval

    async def run(self) -> None:
        while True:
            try:
                archive_ids = await self.archives.pending_wacz()
                prepared = False

                for archive_id in archive_ids:
                    try:
                        await self._prepare(archive_id)
                    except Exception:
                        continue

                    prepared = True
            except asyncio.CancelledError:
                raise
            except Exception:
                prepared = False

            if not prepared:
                await asyncio.sleep(self.poll_interval)

    async def _prepare(self, archive_id: ArchiveID) -> None:
        archive = await self.archives.get(archive_id)
        if archive is None or archive.state != ARCHIVE_CRAWL_COMPLETED:
            return

        manifest = await self.manifests.get(archive_id)
        if manifest is None:
            return

        if archive.manifest_id != manifest.id_:
            raise RuntimeError(f"archive manifest mismatch for {archive_id}")

        artifact = await self.factory.create(manifest)

        prepared = archive.prepare_wacz(artifact.id_, artifact.wacz.digest)

        await self.archives.save(prepared, expected_revision=archive.revision)
