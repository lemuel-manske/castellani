from datetime import UTC, datetime

import pytest

from application.capture.archive_finalization import PendingManifestProcessor
from domain.capture import (
    ArtifactReference,
    CaptureOutcome,
    PageCapture,
    StartCrawl,
    TaskClaim,
    identify_url,
    manifest_key,
)
from ports.capture import (
    ArchiveFinalizationRepository,
    ArchivePublicationRepository,
    CrawlFinalizer,
    CrawlStarter,
    TaskRepository,
)

pytestmark = pytest.mark.integration


async def test_pending_manifest_processor_recovers_a_missed_finalization(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    finalization_repository: ArchiveFinalizationRepository,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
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

    processor = PendingManifestProcessor(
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


WARC_ARTIFACT = ArtifactReference(
    bucket="warcs",
    key="warcs/seed.warc.gz",
    sha256="0" * 64,
    size_bytes=10,
)


def outcome_for(
    claim: TaskClaim,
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
        warc_artifacts=(WARC_ARTIFACT,),
    )
