import asyncio
import json
import logging

from adapters.serialization import manifest_document
from domain.capture import ManifestFinalization, ManifestSource
from ports.artifacts import ManifestArtifacts
from ports.capture import ArchiveFinalizationRepository, CrawlFinalizer

logger = logging.getLogger(__name__)

DEFAULT_POLL_INTERVAL = 0.5


def serialize_manifest(source: ManifestSource) -> bytes:
    document = manifest_document(source)

    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode()


class ArchiveManifestFinalizer(CrawlFinalizer):
    """Writes the immutable crawl manifest and commits its finalization."""

    def __init__(
        self,
        repository: ArchiveFinalizationRepository,
        artifacts: ManifestArtifacts,
    ) -> None:
        self.repository = repository
        self.artifacts = artifacts

    async def __call__(self, archive_id: str) -> None:
        source = await self.repository.read_manifest_source(archive_id)

        if source is None:
            return

        artifact = await self.artifacts.persist_manifest(
            archive_id,
            serialize_manifest(source),
        )

        await self.repository.commit_manifest(
            ManifestFinalization(
                archive_id=archive_id,
                artifact=artifact,
                digest=artifact.sha256,
                occurred_at=source.run.closed_at,
                seed_succeeded=source.seed_succeeded,
                captured_count=len(source.snapshots),
                failed_count=len(source.failures),
            )
        )


class PendingManifestProcessor:
    """Recovers finalization that was not committed by a page-task worker."""

    def __init__(
        self,
        repository: ArchiveFinalizationRepository,
        finalizer: CrawlFinalizer,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
    ) -> None:
        if poll_interval <= 0:
            raise ValueError("poll interval must be positive")

        self.repository = repository
        self.finalizer = finalizer
        self.poll_interval = poll_interval

    async def run(self) -> None:
        while True:
            try:
                finalized = await self.finalize_pending_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("pending manifest recovery cycle failed")
                finalized = False

            if not finalized:
                await asyncio.sleep(self.poll_interval)

    async def finalize_pending_once(self) -> bool:
        archive_ids = await self.repository.pending_manifest_archives()
        finalized = 0

        for archive_id in archive_ids:
            try:
                await self.finalizer(archive_id)
            except Exception:
                logger.exception(
                    "failed to finalize pending manifest for archive %s",
                    archive_id,
                )

                continue

            finalized += 1

        return finalized > 0
