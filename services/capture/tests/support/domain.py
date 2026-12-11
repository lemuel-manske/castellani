from domain.capture import (
    URL,
    Archive,
    ArchiveEvent,
    ArchiveRevisionConflict,
    ArchiveStore,
    CrawlManifest,
    CrawlManifestStore,
    DeadLetter,
    DeadLetterStore,
    DiscoveredPage,
    DiscoveryStore,
    PreparationLease,
    Task,
    TaskStore,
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
        self.failed: list[tuple[str, URL]] = []

    async def find_by_page(self, archive_id: str, page_id: str) -> Task | None:
        return None

    async def fail_pending(
        self, archive_id: str, url: URL, reason_code: str, message: str
    ) -> None:
        self.failed.append((archive_id, url))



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


class FakeDiscoveryStore(DiscoveryStore):
    def __init__(self) -> None:
        self.pages: dict[URL, DiscoveredPage] = {}

    def find(self, archive_id: str, url: URL) -> DiscoveredPage | None:
        return self.pages.get(url)
