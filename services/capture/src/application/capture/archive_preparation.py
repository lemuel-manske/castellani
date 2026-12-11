import asyncio
import logging
from datetime import UTC, datetime

from domain.capture import (
    ARCHIVE_CRAWL_COMPLETED,
    ArchiveStore,
    CrawlManifestStore,
    PreparationLease,
    PreparationLeaseLost,
    WACZArtifactFactory,
)

DEFAULT_POLL_INTERVAL = 0.5
DEFAULT_LEASE_DURATION = 60.0

logger = logging.getLogger(__name__)


class ArchivePreparer:
    """Prepares a WACZ for every archive whose crawl has completed."""

    def __init__(
        self,
        archives: ArchiveStore,
        manifests: CrawlManifestStore,
        factory: WACZArtifactFactory,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        lease_duration: float = DEFAULT_LEASE_DURATION,
    ) -> None:
        if poll_interval <= 0 or lease_duration <= 0:
            raise ValueError("poll interval and lease duration must be positive")

        self.archives = archives
        self.manifests = manifests
        self.factory = factory
        self.poll_interval = poll_interval
        self.lease_duration = lease_duration

    async def run(self) -> None:
        while True:
            try:
                prepared = await self._prepare_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("archive preparation failed")
                prepared = False

            if not prepared:
                await asyncio.sleep(self.poll_interval)

    async def _prepare_once(self) -> bool:
        lease = await self.archives.claim_preparation(self.lease_duration)

        if lease is None:
            return False

        leases = [lease]

        stop = asyncio.Event()

        heartbeat = asyncio.create_task(self._renew(leases, stop))
        operation = asyncio.create_task(self._prepare(leases))

        try:
            done, _ = await asyncio.wait(
                (heartbeat, operation), return_when=asyncio.FIRST_COMPLETED
            )

            if heartbeat in done:
                await heartbeat
                raise PreparationLeaseLost("preparation heartbeat stopped unexpectedly")

            await operation
            stop.set()
            await heartbeat

            return True
        finally:
            stop.set()

            for task in (heartbeat, operation):
                if not task.done():
                    task.cancel()

            await asyncio.gather(heartbeat, operation, return_exceptions=True)

            try:
                await self.archives.release_preparation(leases[0])
            except Exception:
                logger.exception("failed to release preparation lease for %s", lease.archive_id)

    async def _prepare(self, leases: list[PreparationLease]) -> None:
        lease = leases[0]

        archive = await self.archives.get(lease.archive_id)

        if archive is None or archive.state != ARCHIVE_CRAWL_COMPLETED:
            raise RuntimeError(f"archive is not ready for preparation: {lease.archive_id}")

        manifest = await self.manifests.get(lease.archive_id)

        if manifest is None or archive.manifest_id != manifest.id_:
            raise RuntimeError(f"archive manifest mismatch for {lease.archive_id}")

        if not manifest.succeded():
            raise RuntimeError(f"crawl did not succeed for {lease.archive_id}")

        artifact = await self.factory.create(manifest)

        prepared = archive.prepare_wacz(artifact.id_, artifact.wacz.digest)

        await self.archives.save_prepared(prepared, leases[0], expected_revision=archive.revision)

    async def _renew(self, leases: list[PreparationLease], stop: asyncio.Event) -> None:
        while not stop.is_set():
            lease = leases[0]

            remaining = (lease.expires_at - datetime.now(UTC)).total_seconds()

            if remaining <= 0:
                raise PreparationLeaseLost("preparation lease expired")

            try:
                await asyncio.wait_for(stop.wait(), timeout=remaining / 3)
                return
            except TimeoutError:
                pass

            remaining = (lease.expires_at - datetime.now(UTC)).total_seconds()

            if remaining <= 0:
                raise PreparationLeaseLost("preparation lease expired")

            try:
                renewed = await asyncio.wait_for(
                    self.archives.renew_preparation(lease, self.lease_duration),
                    timeout=remaining,
                )
            except TimeoutError as error:
                raise PreparationLeaseLost("preparation lease renewal timed out") from error

            if (
                renewed.archive_id != lease.archive_id
                or renewed.token != lease.token
                or renewed.expires_at <= lease.expires_at
                or renewed.expires_at <= datetime.now(UTC)
            ):
                raise PreparationLeaseLost("invalid preparation lease renewal")

            leases[0] = renewed
