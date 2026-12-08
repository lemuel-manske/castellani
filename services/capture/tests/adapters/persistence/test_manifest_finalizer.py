from datetime import UTC, datetime

import pytest

from application.capture.ports.runtime import CrawlFinalizer
from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import (
    URL,
    ArtifactReference,
    CaptureOutcome,
    CaptureRunMissing,
    Crawl,
    PageCapture,
    PendingPackage,
    Task,
    manifest_key,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.manifest import ManifestRepositoryStore
from domain.capture.outbox import OutboxStore
from domain.capture.package import ArchivePublicationStore
from domain.capture.task import TaskStore

pytestmark = pytest.mark.integration


async def test_finalizer_ignores_an_open_crawl(
    crawl_starter: CrawlStarterStore,
    manifest_finalizer: CrawlFinalizer,
    outbox_repository: OutboxStore,
) -> None:
    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    await manifest_finalizer("archive-1")

    message = await outbox_repository.claim(60.0)

    assert message is not None
    assert message.message_type == CAPTURE_PAGE_EVENT


async def test_repository_lists_pending_manifest_archives(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    finalization_repository: ManifestRepositoryStore,
    manifest_finalizer: CrawlFinalizer,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    assert await finalization_repository.pending_manifest_archives() == ()

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.fail(claim, "capture_failed", "seed capture failed")

    assert await finalization_repository.pending_manifest_archives() == ("archive-1",)

    await manifest_finalizer("archive-1")

    assert await finalization_repository.pending_manifest_archives() == ()


async def test_finalizer_rejects_an_unknown_crawl(
    manifest_finalizer: CrawlFinalizer,
) -> None:
    with pytest.raises(CaptureRunMissing):
        await manifest_finalizer("archive-1")


async def test_finalizer_publishes_a_manifest_for_a_scoped_crawl(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    finalization_repository: ManifestRepositoryStore,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
            allowed_origins=("https://allowed.example/",),
        )
    )

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.fail(claim, "capture_failed", "seed capture failed")
    await manifest_finalizer("archive-1")

    assert await finalization_repository.pending_manifest_archives() == ()


async def test_finalizer_publishes_a_failed_seed_manifest(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.fail(claim, "capture_failed", "seed capture failed")
    await manifest_finalizer("archive-1")

    package = await publication_repository.claim_package(60.0)

    assert package is not None
    assert package.ensure_pending() == PendingPackage(
        archive_id="archive-1",
        manifest_key=manifest_key("archive-1", package.ensure_pending().manifest_digest),
        manifest_digest=package.ensure_pending().manifest_digest,
        closed_at="2027-01-15T08:00:00Z",
        lease_owner="owner-1",
    )


async def test_finalizer_publishes_a_manifest_for_a_completed_seed(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)
    artifact = ArtifactReference(
        bucket="warcs",
        key="warcs/1.warc.gz",
        sha256="0" * 64,
        size_bytes=10,
    )

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.complete(
        claim,
        CaptureOutcome(
            archive_id="archive-1",
            url_key=identity.cannon_url,
            attempt_id=claim.ensure_claimed().attempt_id,
            fence=claim.ensure_claimed().fence,
            snapshot_id="snapshot-1",
            capture=PageCapture(
                requested_url=identity.navigation_url,
                final_url=identity.navigation_url,
                redirect_chain=(),
                status_code=None,
                content_type=None,
                title="",
                captured_at=datetime(2027, 1, 15, 8, 0, tzinfo=UTC),
                discovered_urls=(),
            ),
            warc_artifacts=(artifact,),
        ),
    )

    await manifest_finalizer("archive-1")

    package = await publication_repository.claim_package(60.0)

    assert package is not None
    assert package.ensure_pending() == PendingPackage(
        archive_id="archive-1",
        manifest_key=manifest_key("archive-1", package.ensure_pending().manifest_digest),
        manifest_digest=package.ensure_pending().manifest_digest,
        closed_at="2027-01-15T08:00:00Z",
        lease_owner="owner-1",
    )


async def test_repository_reads_every_completed_snapshot_after_closure(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    finalization_repository: ManifestRepositoryStore,
) -> None:
    seed_url = "https://example.org/"
    discovered_url = "https://example.org/next"
    seed_identity = URL.of(seed_url)
    discovered_identity = URL.of(discovered_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=2,
        )
    )

    seed_claim = await task_repository.claim("archive-1", seed_identity.cannon_url)

    assert seed_claim is not None

    await task_repository.admit_discovered(seed_claim, (discovered_url,))
    await task_repository.complete(
        seed_claim, outcome_for(seed_claim, "snapshot-1", datetime(2027, 1, 15, 8, 0, tzinfo=UTC))
    )

    discovered_claim = await task_repository.claim("archive-1", discovered_identity.cannon_url)

    assert discovered_claim is not None

    await task_repository.complete(
        discovered_claim,
        outcome_for(
            discovered_claim,
            "snapshot-2",
            datetime(2027, 1, 15, 8, 1, tzinfo=UTC),
        ),
    )

    source = await finalization_repository.read_manifest_source("archive-1")

    assert source is not None
    assert [snapshot.snapshot_id for snapshot in source.snapshots] == [
        "snapshot-1",
        "snapshot-2",
    ]
    assert source.seed_succeeded is True


WARC_ARTIFACT = ArtifactReference(
    bucket="warcs",
    key="warcs/seed.warc.gz",
    sha256="0" * 64,
    size_bytes=10,
)


def outcome_for(
    claim: Task,
    snapshot_id: str,
    captured_at: datetime,
) -> CaptureOutcome:
    claimed = claim.ensure_claimed()

    return CaptureOutcome(
        archive_id=claimed.task.archive_id,
        url_key=claimed.task.url_key,
        attempt_id=claimed.attempt_id,
        fence=claimed.fence,
        snapshot_id=snapshot_id,
        capture=PageCapture(
            requested_url=claimed.task.url,
            final_url=claimed.task.url,
            redirect_chain=(),
            status_code=None,
            content_type=None,
            title="",
            captured_at=captured_at,
            discovered_urls=(),
        ),
        warc_artifacts=(WARC_ARTIFACT,),
    )
