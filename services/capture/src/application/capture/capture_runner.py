import asyncio
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from domain.capture import (
    URL,
    CaptureReservation,
    CaptureReservationStore,
    CaptureTasks,
    HostRateLimiter,
    InvalidCaptureClaimRenewal,
    PageStore,
    Snapshot,
    WARCStore,
)

from .ports.worker import PageCapture


class CaptureLeaseLost(RuntimeError):
    pass


class CaptureRunner:
    def __init__(
        self,
        tasks: CaptureTasks,
        pages: PageStore,
        reservations: CaptureReservationStore,
        rate_limiter: HostRateLimiter,
        capture: PageCapture,
        warcs: WARCStore,
        root: Path,
    ) -> None:
        self.tasks = tasks
        self.pages = pages
        self.reservations = reservations
        self.rate_limiter = rate_limiter
        self.capture = capture
        self.warcs = warcs
        self.root = root

    async def __call__(self, archive_id: str, url: str) -> bool:
        claim = await self.tasks.claim(archive_id, URL(url))

        if claim is None:
            return False

        claims = [claim]

        reservations: list[CaptureReservation] = []

        stop = asyncio.Event()
        changed = asyncio.Event()

        async def execute() -> None:
            task = await self.tasks.get_task(claims[0])

            if (
                claim.archive_id != archive_id
                or task.page_id != claim.page_id
                or task.archive_id != claim.archive_id
                or claim.page_id != URL(url)
            ):
                raise CaptureLeaseLost("claimed task does not match requested task")

            page = await self.pages.find(task.page_id)

            if page is None or page.id != task.page_id:
                raise RuntimeError("claimed page is missing or does not match task")

            await self.rate_limiter.wait(page.address.url, claim.attempt_id)

            reservation = await self.reservations.reserve(claim.attempt_id)

            if reservation is None:
                raise CaptureLeaseLost("capture capacity unavailable")

            reservations.append(reservation)
            changed.set()

            self.root.mkdir(parents=True, exist_ok=True)

            with tempfile.TemporaryDirectory(dir=self.root) as directory:
                result = await self.capture.capture(page.address, Path(directory))

                artifacts = [
                    await self.warcs.save(path, task.archive_id) for path in result.warc_files
                ]

                snapshot = Snapshot(
                    id_=str(uuid4()),
                    page_id=task.page_id,
                    archive_id=task.archive_id,
                    capture_attempt_id=claim.attempt_id,
                    captured_at=result.captured_at,
                    address=result.address,
                    warc_artifact_ids=tuple(artifact.id_ for artifact in artifacts),
                    missing_resources=result.missing_resources,
                )

                await self.tasks.complete(claims[0], snapshot, result.outgoing_links)

        async def renew() -> None:
            while not stop.is_set():
                current = claims[0]

                reservation = reservations[0] if reservations else None

                expiry = current.lease_until

                if reservation is not None:
                    expiry = min(expiry, reservation.lease_until)

                remaining = expiry - time.time()

                if remaining <= 0:
                    raise CaptureLeaseLost("capture lease expired")

                changed.clear()

                try:
                    await asyncio.wait_for(changed.wait(), remaining / 3)
                    continue
                except TimeoutError:
                    pass

                renewed = await asyncio.wait_for(self.tasks.renew(current), remaining * 0.8)

                try:
                    current.verify_renewal(renewed, time.time())
                except InvalidCaptureClaimRenewal as error:
                    raise CaptureLeaseLost("invalid task lease renewal") from error
                claims[0] = renewed

                if reservation is not None:
                    remaining = reservation.lease_until - time.time()

                    if remaining <= 0:
                        raise CaptureLeaseLost("capture reservation expired")

                    updated = await asyncio.wait_for(
                        self.reservations.renew(reservation), remaining * 0.8
                    )

                    reservation.verify_renewal(updated, time.time())

                    reservations[0] = updated

        operation = asyncio.create_task(execute())
        heartbeat = asyncio.create_task(renew())

        completed = False

        try:
            done, _ = await asyncio.wait(
                (operation, heartbeat), return_when=asyncio.FIRST_COMPLETED
            )

            if heartbeat in done:
                await heartbeat

                raise CaptureLeaseLost("capture heartbeat stopped")

            await operation

            completed = True

            return True
        finally:
            stop.set()

            for task in (operation, heartbeat):
                if not task.done():
                    task.cancel()

            await asyncio.gather(operation, heartbeat, return_exceptions=True)

            try:
                if reservations:
                    await self.reservations.release(reservations[0])
            finally:
                if not completed:
                    await self.tasks.release(claims[0])
