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

from support.domain import FakeArchiveStore, FakeCrawlManifestStore


@pytest.fixture
def archives() -> ArchiveStore:
    return FakeArchiveStore()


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
def manifests(manifest: CrawlManifest, archives: FakeArchiveStore) -> CrawlManifestStore:
    return FakeCrawlManifestStore(manifest, archives)


async def test_finalization_saves_manifest(
    manifests: FakeCrawlManifestStore,
    archives: FakeArchiveStore,
) -> None:
    await CrawlFinalizer(manifests, archives)("archive-1")

    assert manifests.saved == manifests.manifest


async def test_finalization_records_manifest_on_archive(
    manifests: FakeCrawlManifestStore,
    archives: FakeArchiveStore,
) -> None:
    await CrawlFinalizer(manifests, archives)("archive-1")

    assert archives.archive == Archive(
        "archive-1", state=ARCHIVE_CRAWL_COMPLETED, manifest_id="manifest-1", revision=1
    )


async def test_failed_manifest_save_does_not_complete_archive(
    manifests: FakeCrawlManifestStore,
    archives: FakeArchiveStore,
) -> None:
    manifests.fail_save = True

    with pytest.raises(OSError):
        await CrawlFinalizer(manifests, archives)("archive-1")

    assert archives.archive == Archive("archive-1")


async def test_failed_archive_save_remains_pending(
    manifests: FakeCrawlManifestStore,
    archives: FakeArchiveStore,
) -> None:
    archives.fail_save = True

    with pytest.raises(OSError):
        await CrawlFinalizer(manifests, archives)("archive-1")

    assert await manifests.pending() == ["archive-1"]


async def test_finalization_can_resume_after_archive_save_failure(
    manifests: FakeCrawlManifestStore,
    archives: FakeArchiveStore,
) -> None:
    archives.fail_save = True

    with pytest.raises(OSError):
        await CrawlFinalizer(manifests, archives)("archive-1")

    archives.fail_save = False

    await CrawlFinalizer(manifests, archives)("archive-1")

    assert await manifests.pending() == []


async def test_finalization_retry_does_not_revert_a_prepared_archive(
    manifests: FakeCrawlManifestStore,
    archives: FakeArchiveStore,
) -> None:
    archives.archive = (
        Archive("archive-1")
        .complete_crawl("manifest-1")
        .prepare_wacz("wacz-1", "digest")
    )

    previous = archives.archive

    await CrawlFinalizer(manifests, archives)("archive-1")

    assert archives.archive == previous
