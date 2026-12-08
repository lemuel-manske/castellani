import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

import pytest
from support.clock import SimpleClock
from support.fn import claim_outbox_message

from application.capture.archive_retrieval import ArchiveRetrieval
from contracts.messages import CAPTURE_PAGE_EVENT, PAGE_CAPTURED_EVENT
from domain.capture import (
    URL,
    ArchivePage,
    ArtifactReference,
    CaptureOutcome,
    ClaimedTask,
    Crawl,
    OutOfScopeRedirect,
    PageCapture,
    PageTask,
    Task,
    TaskClaimLostError,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.outbox import OutboxStore
from domain.capture.task import TaskStore

pytestmark = pytest.mark.integration


async def test_unclaimed_failure_cannot_override_a_live_claim(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(Crawl("archive-1", seed_url, max_depth=1, max_pages=10))

    claim = await task_repository.claim("archive-1", identity.cannon_url)
    assert claim is not None

    with pytest.raises(TaskClaimLostError):
        await task_repository.fail_pending(
            "archive-1", identity.cannon_url, "failed", "delivery failed"
        )

    assert await task_repository.claim("archive-1", identity.cannon_url) is None


async def test_unclaimed_failure_can_close_an_expired_claim(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    archive_retrieval: ArchiveRetrieval,
    clock: SimpleClock,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(Crawl("archive-1", seed_url, max_depth=1, max_pages=10))

    claim = await task_repository.claim("archive-1", identity.cannon_url)
    assert claim is not None

    clock.advance(60)

    await task_repository.fail_pending(
        "archive-1", identity.cannon_url, "failed", "delivery failed"
    )

    listing = await archive_retrieval.list_pages("archive-1", 10, None)
    assert listing.items == (
        ArchivePage(
            url=identity.navigation_url,
            status="FAILED",
            error_code="failed",
            outcome_code="CAPTURE_FAILED",
        ),
    )


async def test_claim_returns_the_seeded_page_task(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    assert claim.ensure_claimed() == ClaimedTask(
        task=PageTask(
            archive_id="archive-1",
            url_key=identity.cannon_url,
            url=identity.navigation_url,
            depth=0,
        ),
        attempt_id="attempt-1",
        fence=1,
        lease_until=1_800_000_060.0,
    )


async def test_claim_returns_none_for_an_unknown_page(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
) -> None:
    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    assert await task_repository.claim("archive-1", "missing") is None


async def test_renew_extends_the_lease_without_changing_ownership(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    clock: SimpleClock,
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

    clock.advance(10.0)

    renewed = await task_repository.renew(claim)

    assert renewed.ensure_claimed() == replace(claim.ensure_claimed(), lease_until=1_800_000_070.0)


async def test_renew_rejects_a_released_claim(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.renew(claim)


async def test_release_requeues_the_task_for_a_new_attempt(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    await task_repository.release(claim)

    requeued = await task_repository.claim("archive-1", claim.page.url_key)

    assert requeued is not None
    assert requeued.ensure_claimed() == replace(
        claim.ensure_claimed(), attempt_id="attempt-2", fence=2
    )


async def test_complete_emits_page_captured(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    outbox_repository: OutboxStore,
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

    await task_repository.complete(claim, outcome_for(claim))

    message = await claim_outbox_message(outbox_repository, PAGE_CAPTURED_EVENT)

    assert json.loads(message.envelope) == {
        "messageId": str(uuid5(NAMESPACE_URL, "page-captured:archive-1:snapshot-1")),
        "correlationId": "archive-1",
        "type": PAGE_CAPTURED_EVENT,
        "version": 1,
        "occurredAt": "2027-01-15T08:00:00Z",
        "payload": {
            "archiveId": "archive-1",
            "snapshotId": "snapshot-1",
            "urlKey": claim.page.url_key,
            "url": claim.page.url,
            "finalUrl": claim.page.url,
            "redirectChain": [],
            "capturedAt": "2027-01-15T08:00:00Z",
            "warcArtifacts": [
                {
                    "bucket": "warcs",
                    "key": "warcs/seed.warc.gz",
                    "sha256": "0" * 64,
                    "size_bytes": 10,
                }
            ],
        },
    }


async def test_complete_persists_a_partial_capture_outcome(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)
    missing = "https://example.org/missing.css"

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

    await task_repository.complete(claim, outcome_for(claim, missing_resources=(missing,)))

    listing = await archive_retrieval.list_pages("archive-1", 10, None)

    assert listing.items == (
        ArchivePage(
            url=identity.navigation_url,
            status="CAPTURED",
            snapshot_id="snapshot-1",
            captured_at="2027-01-15T08:00:00Z",
            outcome_code="PARTIAL_CAPTURE",
            missing_resources=(missing,),
        ),
    )


async def test_complete_persists_an_unsupported_content_outcome(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    archive_retrieval: ArchiveRetrieval,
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

    await task_repository.complete(claim, outcome_for(claim, content_type="application/pdf"))

    listing = await archive_retrieval.list_pages("archive-1", 10, None)

    assert listing.items == (
        ArchivePage(
            url=identity.navigation_url,
            status="CAPTURED",
            snapshot_id="snapshot-1",
            captured_at="2027-01-15T08:00:00Z",
            outcome_code="UNSUPPORTED_CONTENT",
        ),
    )


async def test_complete_admits_discovered_pages(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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
    discovered_url = "https://example.org/next"

    assert claim is not None

    await task_repository.admit_discovered(claim, (discovered_url,))

    identity = URL.of(discovered_url)
    discovered = await task_repository.claim("archive-1", identity.cannon_url)

    assert discovered is not None
    assert discovered.ensure_claimed() == ClaimedTask(
        task=PageTask(
            archive_id="archive-1",
            url_key=identity.cannon_url,
            url=identity.navigation_url,
            depth=1,
        ),
        attempt_id="attempt-2",
        fence=1,
        lease_until=1_800_000_060.0,
    )


async def test_complete_rejects_a_stale_claim(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.complete(claim, outcome_for(claim))


async def test_fail_marks_the_task_as_failed(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    await task_repository.fail(claim, "capture_failed", "capture failed")

    assert await task_repository.claim("archive-1", claim.page.url_key) is None


async def test_fail_persists_a_capture_failed_outcome(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    archive_retrieval: ArchiveRetrieval,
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

    await task_repository.fail(claim, "navigation_failed", "navigation failed")

    listing = await archive_retrieval.list_pages("archive-1", 10, None)

    assert listing.items == (
        ArchivePage(
            url=identity.navigation_url,
            status="FAILED",
            error_code="navigation_failed",
            outcome_code="CAPTURE_FAILED",
        ),
    )


async def test_fail_rejects_a_stale_claim(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.fail(claim, "capture_failed", "capture failed")


async def test_admit_discovered_respects_the_page_limit(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    await task_repository.admit_discovered(
        claim,
        (
            "https://example.org/second",
            "https://example.org/third",
        ),
    )

    second = URL.of("https://example.org/second")
    third = URL.of("https://example.org/third")

    assert await task_repository.claim("archive-1", second.cannon_url) is not None
    assert await task_repository.claim("archive-1", third.cannon_url) is None


async def test_admit_discovered_ignores_out_of_scope_pages(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
            allowed_origins=("https://other.example",),
        )
    )

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.admit_discovered(
        claim,
        (
            "https://example.org/allowed",
            "https://other.example/allowed",
            "https://elsewhere.test/blocked",
        ),
    )

    allowed = URL.of("https://example.org/allowed")
    configured = URL.of("https://other.example/allowed")
    blocked = URL.of("https://elsewhere.test/blocked")

    assert await task_repository.claim("archive-1", allowed.cannon_url) is not None
    assert await task_repository.claim("archive-1", configured.cannon_url) is not None
    assert await task_repository.claim("archive-1", blocked.cannon_url) is None


async def test_admit_discovered_respects_the_maximum_depth(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
) -> None:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=0,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.admit_discovered(claim, ("https://example.org/child",))

    child = URL.of("https://example.org/child")

    assert await task_repository.claim("archive-1", child.cannon_url) is None


async def test_admit_discovered_rejects_an_out_of_scope_redirect(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    with pytest.raises(OutOfScopeRedirect):
        await task_repository.admit_discovered(
            claim,
            (),
            final_url="https://other.example/landing",
            redirect_chain=("https://other.example/landing",),
        )


async def test_admit_discovered_rejects_a_stale_parent_claim(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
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

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.admit_discovered(claim, ("https://example.org/next",))


async def test_shorter_path_requeues_a_skipped_descendant_without_recapturing(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    outbox_repository: OutboxStore,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    a_url = "https://example.org/a"
    b_url = "https://example.org/b"
    c_url = "https://example.org/c"
    d_url = "https://example.org/d"
    seed = URL.of(seed_url)
    a = URL.of(a_url)
    b = URL.of(b_url)
    c = URL.of(c_url)
    d = URL.of(d_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=3,
            max_pages=10,
        )
    )

    seed_claim = await task_repository.claim("archive-1", seed.cannon_url)

    assert seed_claim is not None

    await task_repository.admit_discovered(seed_claim, (a_url,))
    await task_repository.release(seed_claim)
    await drain_outbox(outbox_repository)

    a_claim = await task_repository.claim("archive-1", a.cannon_url)

    assert a_claim is not None

    await task_repository.admit_discovered(a_claim, (b_url,))
    await task_repository.complete(
        a_claim, outcome_for(a_claim, snapshot_id="snapshot-a", discovered_urls=(b_url,))
    )
    await drain_outbox(outbox_repository)

    b_claim = await task_repository.claim("archive-1", b.cannon_url)

    assert b_claim is not None

    await task_repository.admit_discovered(b_claim, (c_url,))
    await task_repository.complete(
        b_claim, outcome_for(b_claim, snapshot_id="snapshot-b", discovered_urls=(c_url,))
    )
    await drain_outbox(outbox_repository)

    c_claim = await task_repository.claim("archive-1", c.cannon_url)

    assert c_claim is not None

    await task_repository.admit_discovered(c_claim, (d_url,))
    await task_repository.complete(
        c_claim, outcome_for(c_claim, snapshot_id="snapshot-c", discovered_urls=(d_url,))
    )
    await drain_outbox(outbox_repository)

    seed_claim = await task_repository.claim("archive-1", seed.cannon_url)

    assert seed_claim is not None

    await task_repository.admit_discovered(seed_claim, (b_url,))

    state = await depth_correction_state(
        "archive-1",
        b,
        c,
        d,
        outbox_repository,
        archive_retrieval,
    )

    assert state == DepthCorrectionState(
        b_depth=1,
        c_depth=2,
        d_depth=3,
        b_status="CAPTURED",
        c_status="CAPTURED",
        capture_page_keys=(d.cannon_url,),
    )


@dataclass(frozen=True)
class DepthCorrectionState:
    b_depth: int
    c_depth: int
    d_depth: int | None
    b_status: str
    c_status: str
    capture_page_keys: tuple[str, ...]


async def depth_correction_state(
    archive_id: str,
    b: URL,
    c: URL,
    d: URL,
    outbox_repository: OutboxStore,
    archive_retrieval: ArchiveRetrieval,
) -> DepthCorrectionState:
    pages = await archive_retrieval.list_pages(archive_id, 10, None)
    page_by_url = {page.url: page for page in pages.items}
    b_page = page_by_url[b.navigation_url]
    c_page = page_by_url[c.navigation_url]
    d_page = page_by_url.get(d.navigation_url)

    return DepthCorrectionState(
        b_depth=b_page.min_depth,
        c_depth=c_page.min_depth,
        d_depth=d_page.min_depth if d_page is not None else None,
        b_status=b_page.status,
        c_status=c_page.status,
        capture_page_keys=await capture_page_keys(outbox_repository),
    )


async def capture_page_keys(outbox_repository: OutboxStore) -> tuple[str, ...]:
    keys: list[str] = []

    while True:
        message = await outbox_repository.claim(60.0)

        if message is None:
            return tuple(keys)

        envelope = json.loads(message.envelope)

        if envelope["type"] == CAPTURE_PAGE_EVENT:
            keys.append(envelope["payload"]["urlKey"])

        await outbox_repository.confirm(message)


async def drain_outbox(outbox_repository: OutboxStore) -> None:
    while True:
        message = await outbox_repository.claim(60.0)

        if message is None:
            return

        await outbox_repository.confirm(message)


def outcome_for(
    claim: Task,
    *,
    snapshot_id: str = "snapshot-1",
    discovered_urls: tuple[str, ...] = (),
    content_type: str | None = None,
    missing_resources: tuple[str, ...] = (),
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
            content_type=content_type,
            title="",
            captured_at=datetime(2027, 1, 15, 8, tzinfo=UTC),
            discovered_urls=discovered_urls,
        ),
        warc_artifacts=(
            ArtifactReference(
                bucket="warcs",
                key="warcs/seed.warc.gz",
                sha256="0" * 64,
                size_bytes=10,
            ),
        ),
        missing_resources=missing_resources,
    )
