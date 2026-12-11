from datetime import UTC, datetime

import pytest

from domain.capture import (
    ARCHIVE_CRAWL_COMPLETED,
    Archive,
    ArchiveStore,
    CrawlFinalizer,
    CrawlManifest,
    CrawlManifestStore,
)


class Archives(ArchiveStore):
    def __init__(self) -> None:
        self.archive: Archive | None = Archive("archive-1")
        self.fail_save = False

    async def get(self, archive_id: str) -> Archive | None:
        if self.archive is not None and self.archive.id_ == archive_id:
            return self.archive
        return None

    async def save(self, archive: Archive) -> None:
        if self.fail_save:
            raise OSError("archive save failed")
        self.archive = archive

    async def pending_wacz(self) -> list[str]:
        return []


class Manifests(CrawlManifestStore):
    def __init__(self, manifest: CrawlManifest, archives: Archives) -> None:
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


@pytest.fixture
def archives() -> Archives:
    return Archives()


@pytest.fixture
def manifest() -> CrawlManifest:
    return CrawlManifest(
        id_="manifest-1",
        archive_id="archive-1",
        failed_page_ids=(),
        snapshot_ids=("snapshot-1",),
        warc_artifact_ids=("warc-1",),
        closed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


@pytest.fixture
def manifests(manifest: CrawlManifest, archives: Archives) -> Manifests:
    return Manifests(manifest, archives)


async def test_finalization_saves_manifest(manifests: Manifests, archives: Archives) -> None:
    await CrawlFinalizer(manifests, archives)("archive-1")
    assert manifests.saved == manifests.manifest


async def test_finalization_records_manifest_on_archive(
    manifests: Manifests, archives: Archives
) -> None:
    await CrawlFinalizer(manifests, archives)("archive-1")
    assert archives.archive == Archive(
        "archive-1", state=ARCHIVE_CRAWL_COMPLETED, manifest_id="manifest-1"
    )


async def test_failed_manifest_save_does_not_complete_archive(
    manifests: Manifests, archives: Archives
) -> None:
    manifests.fail_save = True
    with pytest.raises(OSError):
        await CrawlFinalizer(manifests, archives)("archive-1")
    assert archives.archive == Archive("archive-1")


async def test_failed_archive_save_remains_pending(
    manifests: Manifests, archives: Archives
) -> None:
    archives.fail_save = True
    with pytest.raises(OSError):
        await CrawlFinalizer(manifests, archives)("archive-1")
    assert await manifests.pending() == ["archive-1"]


async def test_finalization_can_resume_after_archive_save_failure(
    manifests: Manifests, archives: Archives
) -> None:
    archives.fail_save = True
    with pytest.raises(OSError):
        await CrawlFinalizer(manifests, archives)("archive-1")

    archives.fail_save = False
    await CrawlFinalizer(manifests, archives)("archive-1")
    assert await manifests.pending() == []


async def test_finalization_retry_does_not_revert_a_prepared_archive(
    manifests: Manifests, archives: Archives
) -> None:
    archives.archive = (
        Archive("archive-1")
        .complete_crawl("manifest-1")
        .prepare_wacz("wacz-1", "digest")
    )
    previous = archives.archive
    await CrawlFinalizer(manifests, archives)("archive-1")
    assert archives.archive == previous
