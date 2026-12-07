from datetime import UTC, datetime

import pytest

from application.capture.archive_finalization import PendingManifestRecover
from application.capture.ports.runtime import CrawlFinalizer
from domain.capture import (
    URL,
    ArtifactReference,
    CaptureOutcome,
    ClaimedTask,
    Crawl,
    PageCapture,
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

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.complete(
        outcome_for(claim, "snapshot-1", datetime(2027, 1, 15, 8, tzinfo=UTC))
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
    assert package.manifest_key == manifest_key("archive-1", package.manifest_digest)


def outcome_for(
    claim: ClaimedTask,
    snapshot_id: str,
    captured_at: datetime,
) -> CaptureOutcome:
    return CaptureOutcome(
        archive_id=claim.task.archive_id,
        url_key=claim.task.url_key,
        attempt_id=claim.attempt_id,
        fence=claim.fence,
        snapshot_id=snapshot_id,
        capture=PageCapture(
            requested_url=claim.task.url,
            final_url=claim.task.url,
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
