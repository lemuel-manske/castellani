from datetime import UTC, datetime

import pytest

from application.capture.archive_finalization import PendingManifestRecover
from application.capture.ports.runtime import CrawlFinalizer
from domain.capture import (
    URL,
    ArtifactReference,
    CaptureOutcome,
    Crawl,
    PageCapture,
    Task,
    manifest_key,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.manifest import ManifestRepositoryStore
from domain.capture.package import ArchivePublicationStore
from domain.capture.task import TaskStore

pytestmark = pytest.mark.integration


async def test_pending_manifest_processor_recovers_a_missed_finalization(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    finalization_repository: ManifestRepositoryStore,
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
            max_pages=2,
        )
    )

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.complete(
        claim, outcome_for(claim, "snapshot-1", datetime(2027, 1, 15, 8, tzinfo=UTC))
    )

    assert await finalization_repository.pending_manifest_archives() == ("archive-1",)

    processor = PendingManifestRecover(
        repository=finalization_repository,
        finalizer=manifest_finalizer,
    )

    assert await processor.finalize_pending_once() is True

    assert await finalization_repository.pending_manifest_archives() == ()
    assert await processor.finalize_pending_once() is False

    package = await publication_repository.claim_package(60.0)

    assert package is not None
    assert package.archive_id == "archive-1"
    pending = package.ensure_pending()

    assert pending.manifest_key == manifest_key("archive-1", pending.manifest_digest)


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
        warc_artifacts=(
            ArtifactReference(
                bucket="warcs",
                key="warcs/seed.warc.gz",
                sha256="0" * 64,
                size_bytes=10,
            ),
        ),
    )
