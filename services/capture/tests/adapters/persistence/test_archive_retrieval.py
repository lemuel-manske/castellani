from dataclasses import replace
from datetime import UTC, datetime
from hashlib import md5
from pathlib import Path

import pytest
from support.package_transitions import prepare_package as do_prepare_package
from support.package_transitions import publish_package as do_publish_package

from application.capture.archive_retrieval import ArchiveRetrieval
from application.capture.ports.runtime import CrawlFinalizer
from domain.capture import (
    URL,
    ArchivePage,
    ArtifactReference,
    CaptureOutcome,
    Crawl,
    InvalidPageLimit,
    PageCapture,
    PageListing,
    PreparedPackage,
    PublishedPackage,
    SnapshotReference,
    Task,
    WACZObject,
    WACZRangeNotSatisfiable,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.package import ArchivePublicationStore, PackageArtifactsStore
from domain.capture.task import TaskStore

pytestmark = pytest.mark.integration

WACZ_BYTES = b"0123456789"
WACZ_FINGERPRINT = f'"{md5(WACZ_BYTES).hexdigest()}"'


async def test_list_pages_returns_the_seeded_page(
    crawl_starter: CrawlStarterStore,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await start_archive(crawl_starter)

    listing = await archive_retrieval.list_pages("archive-1", 10, None)

    assert listing == PageListing(
        items=(ArchivePage(url=identity.navigation_url, status="PENDING"),),
        next_cursor=None,
    )


async def test_list_pages_paginates_over_discovered_pages(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    discovered_url = "https://example.org/next"
    await start_archive(crawl_starter)
    claim = await task_repository.claim("archive-1", URL.of(seed_url).cannon_url)

    assert claim is not None

    await task_repository.admit_discovered(claim, (discovered_url,))

    first = await archive_retrieval.list_pages("archive-1", 1, None)

    assert first.next_cursor is not None

    second = await archive_retrieval.list_pages("archive-1", 1, first.next_cursor)

    urls = {item.url for page in (first, second) for item in page.items}

    assert urls == {seed_url, discovered_url}
    assert second.next_cursor is None


async def test_list_pages_rejects_an_invalid_limit(
    archive_retrieval: ArchiveRetrieval,
) -> None:
    with pytest.raises(InvalidPageLimit):
        await archive_retrieval.list_pages("archive-1", 0, None)


async def test_read_snapshot_returns_the_completed_snapshot(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await start_archive(crawl_starter)

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.complete(claim, outcome_for(claim))

    snapshot = await archive_retrieval.read_snapshot("archive-1", "snapshot-1")

    assert snapshot == SnapshotReference(
        archive_id="archive-1",
        snapshot_id="snapshot-1",
        url=identity.navigation_url,
        final_url=identity.navigation_url,
        captured_at="2027-01-15T08:00:00Z",
        content_type=None,
    )


async def test_read_snapshot_returns_none_for_an_unknown_snapshot(
    archive_retrieval: ArchiveRetrieval,
) -> None:
    assert await archive_retrieval.read_snapshot("archive-1", "missing") is None


async def test_read_wacz_returns_the_published_object(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    package_artifacts: PackageArtifactsStore,
    archive_retrieval: ArchiveRetrieval,
    tmp_path: Path,
) -> None:
    await publish_archive(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
        package_artifacts,
        tmp_path,
    )

    wacz = await archive_retrieval.read_wacz("archive-1")

    assert wacz is not None

    body = await wacz.consume()

    assert replace(wacz, body=None) == WACZObject(
        body=None,
        content_length=len(WACZ_BYTES),
        fingerprint=WACZ_FINGERPRINT,
        last_modified=wacz.last_modified,
        partial=False,
    )

    assert body == WACZ_BYTES


async def test_read_wacz_returns_metadata_only(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    package_artifacts: PackageArtifactsStore,
    archive_retrieval: ArchiveRetrieval,
    tmp_path: Path,
) -> None:
    await publish_archive(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
        package_artifacts,
        tmp_path,
    )

    wacz = await archive_retrieval.read_wacz("archive-1", metadata_only=True)

    assert wacz is not None

    assert wacz == WACZObject(
        body=None,
        content_length=len(WACZ_BYTES),
        fingerprint=WACZ_FINGERPRINT,
        last_modified=wacz.last_modified,
        partial=False,
    )


async def test_read_wacz_returns_a_byte_range(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    package_artifacts: PackageArtifactsStore,
    archive_retrieval: ArchiveRetrieval,
    tmp_path: Path,
) -> None:
    await publish_archive(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
        package_artifacts,
        tmp_path,
    )

    wacz = await archive_retrieval.read_wacz("archive-1", range_=(2, 5))

    assert wacz is not None

    body = await wacz.consume()

    assert replace(wacz, body=None) == WACZObject(
        body=None,
        start=2,
        end=5,
        content_length=10,
        partial=True,
        fingerprint=WACZ_FINGERPRINT,
        last_modified=wacz.last_modified,
    )

    assert body == WACZ_BYTES[2:6]


async def test_read_wacz_honors_a_matching_if_range(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    package_artifacts: PackageArtifactsStore,
    archive_retrieval: ArchiveRetrieval,
    tmp_path: Path,
) -> None:
    await publish_archive(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
        package_artifacts,
        tmp_path,
    )

    wacz = await archive_retrieval.read_wacz(
        "archive-1", range_=(0, 2), fingerprint=WACZ_FINGERPRINT
    )

    assert wacz is not None

    assert wacz.start == 0
    assert wacz.end == 2
    assert wacz.content_length == 10


async def test_read_wacz_ignores_a_range_with_a_stale_if_range(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    package_artifacts: PackageArtifactsStore,
    archive_retrieval: ArchiveRetrieval,
    tmp_path: Path,
) -> None:
    await publish_archive(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
        package_artifacts,
        tmp_path,
    )

    wacz = await archive_retrieval.read_wacz("archive-1", range_=(0, 2), fingerprint="stale")

    assert wacz is not None


async def test_read_wacz_rejects_an_unsatisfiable_range(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    package_artifacts: PackageArtifactsStore,
    archive_retrieval: ArchiveRetrieval,
    tmp_path: Path,
) -> None:
    await publish_archive(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
        package_artifacts,
        tmp_path,
    )

    with pytest.raises(WACZRangeNotSatisfiable) as raised:
        await archive_retrieval.read_wacz("archive-1", range_=(20, 25))

    assert raised.value.content_length == len(WACZ_BYTES)


async def test_read_wacz_returns_none_before_publication(
    crawl_starter: CrawlStarterStore,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    await start_archive(crawl_starter)

    assert await archive_retrieval.read_wacz("archive-1") is None


async def test_read_wacz_returns_none_for_an_unknown_archive(
    archive_retrieval: ArchiveRetrieval,
) -> None:
    assert await archive_retrieval.read_wacz("missing") is None


async def start_archive(crawl_starter: CrawlStarterStore) -> None:
    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )


def outcome_for(claim: Task) -> CaptureOutcome:
    claimed = claim.ensure_claimed()

    return CaptureOutcome(
        archive_id=claimed.task.archive_id,
        url_key=claimed.task.url_key,
        attempt_id=claimed.attempt_id,
        fence=claimed.fence,
        snapshot_id="snapshot-1",
        capture=PageCapture(
            requested_url=claimed.task.url,
            final_url=claimed.task.url,
            redirect_chain=(),
            status_code=None,
            content_type=None,
            title="",
            captured_at=datetime(2027, 1, 15, 8, tzinfo=UTC),
            discovered_urls=(),
        ),
        warc_artifacts=(
            ArtifactReference(
                bucket="warcs",
                key="warcs/seed.warc.gz",
                sha256="0" * 64,
                size_bytes=10,
            ),
        ),
    )


async def publish_archive(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    package_artifacts: PackageArtifactsStore,
    tmp_path: Path,
) -> ArtifactReference:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await start_archive(crawl_starter)

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.complete(claim, outcome_for(claim))
    await manifest_finalizer("archive-1")

    package = await publication_repository.claim_package(60.0)

    assert package is not None

    path = tmp_path / "archive.wacz"
    path.write_bytes(WACZ_BYTES)
    manifest_digest = package.ensure_pending().manifest_digest
    artifact = await package_artifacts.persist_package(path, "archive-1", manifest_digest)

    await do_prepare_package(
        publication_repository,
        package.ensure_pending(),
        PreparedPackage(
            archive_id="archive-1",
            artifact=artifact,
            manifest_digest=package.ensure_pending().manifest_digest,
            occurred_at="2027-01-15T09:00:00Z",
            lease_owner=package.ensure_pending().lease_owner,
        ),
    )

    await do_publish_package(
        publication_repository,
        PublishedPackage(
            archive_id="archive-1",
            correlation_id="coordinator-1",
            decision_version=1,
            package_digest=artifact.sha256,
            occurred_at="2027-01-15T10:00:00Z",
        ),
    )

    return artifact
