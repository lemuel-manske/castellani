import time
from pathlib import Path

from domain.capture import (
    URL,
    WARC,
    Address,
    Archive,
    ArchiveEvent,
    ArchiveRevisionConflict,
    ArchiveStore,
    CaptureClaim,
    CaptureReservation,
    CaptureReservationStore,
    CaptureTasks,
    CrawlManifest,
    CrawlManifestStore,
    DeadLetter,
    DeadLetterStore,
    HostRateLimiter,
    Page,
    PageBatch,
    PageID,
    PageStore,
    PreparationLease,
    Snapshot,
    Task,
    TaskCaptured,
    TaskStore,
    WARCArtifact,
    WARCStore,
)


class FakeDeadLetterStore(DeadLetterStore):
    def __init__(self) -> None:
        self.letters: dict[str, DeadLetter] = {}
        self.resolved: list[str] = []

    async def record(self, letter: DeadLetter) -> None:
        self.letters[letter.message_id] = letter

    async def find(self, message_id: str) -> DeadLetter | None:
        return self.letters.get(message_id)

    async def resolve(self, message_id: str) -> None:
        self.resolved.append(message_id)


class FakeTaskStore(TaskStore):
    def __init__(self) -> None:
        self.failed: list[tuple[str, PageID]] = []
        self.tasks: dict[tuple[str, PageID], Task] = {}
        self.captures: dict[tuple[str, PageID], TaskCaptured] = {}

    async def find(self, archive_id: str, page_id: PageID) -> Task | None:
        return self.tasks.get((archive_id, page_id))

    async def find_capture(self, archive_id: str, page_id: PageID) -> TaskCaptured | None:
        return self.captures.get((archive_id, page_id))

    async def fail_pending(
        self, archive_id: str, page_id: PageID, reason_code: str, message: str
    ) -> None:
        self.failed.append((archive_id, page_id))


class FakeArchiveStore(ArchiveStore):
    def __init__(self) -> None:
        self.archive: Archive | None = Archive("archive-1")

        self.fail_save = False
        self.outbox: list[ArchiveEvent] = []

    async def get(self, archive_id: str) -> Archive | None:
        if self.archive is not None and self.archive.id_ == archive_id:
            return self.archive

        return None

    async def save(self, archive: Archive, expected_revision: int) -> None:
        if self.fail_save:
            raise OSError("archive save failed")

        if self.archive is None or self.archive.revision != expected_revision:
            raise ArchiveRevisionConflict

        if archive.revision != expected_revision + 1:
            raise ValueError("invalid revision")

        self.outbox.extend(archive.events)
        self.archive = archive.without_events()

    async def claim_preparation(self, lease_duration: float) -> PreparationLease | None:
        return None

    async def renew_preparation(
        self, lease: PreparationLease, lease_duration: float
    ) -> PreparationLease:
        raise NotImplementedError

    async def release_preparation(self, lease: PreparationLease) -> None:
        raise NotImplementedError

    async def save_prepared(
        self, archive: Archive, lease: PreparationLease, expected_revision: int
    ) -> None:
        raise NotImplementedError


class FakeCrawlManifestStore(CrawlManifestStore):
    def __init__(self, manifest: CrawlManifest, archives: FakeArchiveStore) -> None:
        self.manifest = manifest
        self.archives = archives

        self.saved: CrawlManifest | None = None

        self.fail_save = False

    async def get(self, archive_id: str) -> CrawlManifest | None:
        return self.manifest if self.manifest.archive_id == archive_id else None

    async def pending(self) -> list[str]:
        archive = await self.archives.get(self.manifest.archive_id)

        if archive is None or archive.manifest_id != self.manifest.id_:
            return [self.manifest.archive_id]

        return []

    async def save(self, manifest: CrawlManifest) -> None:
        if self.fail_save:
            raise OSError("manifest save failed")

        if self.saved is not None and self.saved != manifest:
            raise ValueError("manifest conflicts with saved artifact")

        self.saved = manifest


class FakeCaptureTasks(CaptureTasks):
    def __init__(self) -> None:
        self.task = Task("archive", URL.of("https://example.com"), 0)

        self.claimed = CaptureClaim(
            archive_id="archive",
            page_id=self.task.page_id,
            attempt_id="attempt",
            fence=1,
            lease_until=time.time() + 60,
        )
        self.snapshot: Snapshot | None = None
        self.links: tuple[str, ...] = ()
        self.released = False

    async def claim(self, archive_id: str, url: URL) -> CaptureClaim | None:
        return self.claimed

    async def renew(self, claim: CaptureClaim) -> CaptureClaim:
        now = time.time()

        return claim.renew(now + 120, now)

    async def get_task(self, claim: CaptureClaim) -> Task:
        return self.task

    async def complete(
        self, claim: CaptureClaim, snapshot: Snapshot, outgoing_links: tuple[str, ...]
    ) -> None:
        self.snapshot = snapshot
        self.links = outgoing_links

    async def release(self, claim: CaptureClaim) -> None:
        self.released = True


class FakePageStore(PageStore):
    def __init__(self) -> None:
        self.page: Page | None = Page(Address.of("https://example.com"))
        self.pages: dict[PageID, Page] = {}

    async def find(self, page_id: PageID) -> Page | None:
        if self.page is not None and self.page.id == page_id:
            return self.page

        return self.pages.get(page_id)

    async def get_all(self, archive_id: str, limit: int, cursor: str | None) -> PageBatch:
        raise NotImplementedError


class FakeCaptureReservationStore(CaptureReservationStore):
    def __init__(self) -> None:
        self.available = True
        self.released = False

    async def reserve(self, attempt_id: str) -> CaptureReservation | None:
        if not self.available:
            return None

        return CaptureReservation("reservation", attempt_id, 1, time.time() + 60)

    async def renew(self, reservation: CaptureReservation) -> CaptureReservation:
        return CaptureReservation(
            reservation.reservation_id, reservation.attempt_id, reservation.fence, time.time() + 120
        )

    async def release(self, reservation: CaptureReservation) -> None:
        self.released = True


class FakeHostRateLimiter(HostRateLimiter):
    async def wait(self, url: URL, attempt_id: str) -> None:
        pass


class FakeWARCStore(WARCStore):
    async def save(self, source: Path, archive_id: str) -> WARCArtifact:
        return WARCArtifact("warc-1", WARC("digest", len(source.read_bytes())))

    async def download(self, artifact_id: str, dest: Path) -> Path:
        raise NotImplementedError
