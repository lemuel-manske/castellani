import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

import pytest
from support.clock import SimpleClock
from support.fn import claim_outbox_message

from application.capture.archive_retrieval import ArchiveRetrieval
from application.capture.browser_cookies import BrowserCookie
from contracts.messages import CAPTURE_PAGE_EVENT, PAGE_CAPTURED_EVENT
from domain.capture import (
    ArchivePage,
    ArtifactReference,
    AuthGenerationChanged,
    AuthWait,
    AuthWaitPage,
    CaptureOutcome,
    OutOfScopeRedirect,
    PageCapture,
    PageTask,
    StartCrawl,
    TaskClaim,
    TaskClaimLostError,
    URLIdentity,
    identify_url,
)
from ports.browser_auth import BrowserAuthStore
from ports.capture import CrawlStarter, OutboxRepository, TaskRepository

pytestmark = pytest.mark.integration

WARC_ARTIFACT = ArtifactReference(
    bucket="warcs",
    key="warcs/seed.warc.gz",
    sha256="0" * 64,
    size_bytes=10,
)


async def test_claim_returns_the_seeded_page_task(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim == TaskClaim(
        task=PageTask(
            archive_id="archive-1",
            url_key=identity.url_key,
            url=identity.navigation_url,
            depth=0,
        ),
        attempt_id="attempt-1",
        fence=1,
        lease_until=1_800_000_060.0,
    )


async def test_claim_returns_none_for_an_unknown_page(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    assert await task_repository.claim("archive-1", "missing") is None


async def test_renew_extends_the_lease_without_changing_ownership(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    clock: SimpleClock,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    clock.advance(10.0)

    renewed = await task_repository.renew(claim)

    assert renewed == replace(claim, lease_until=1_800_000_070.0)


async def test_renew_rejects_a_released_claim(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.renew(claim)


async def test_release_requeues_the_task_for_a_new_attempt(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.release(claim)

    requeued = await task_repository.claim("archive-1", claim.task.url_key)

    assert requeued == replace(claim, attempt_id="attempt-2", fence=2)


async def test_complete_emits_page_captured(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    outbox_repository: OutboxRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.complete(outcome_for(claim))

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
            "urlKey": claim.task.url_key,
            "url": claim.task.url,
            "finalUrl": claim.task.url,
            "redirectChain": [],
            "capturedAt": "2027-01-15T08:00:00Z",
            "warcArtifacts": [
                {
                    "bucket": WARC_ARTIFACT.bucket,
                    "key": WARC_ARTIFACT.key,
                    "sha256": WARC_ARTIFACT.sha256,
                    "sizeBytes": WARC_ARTIFACT.size_bytes,
                }
            ],
        },
    }


async def test_complete_persists_a_partial_capture_outcome(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)
    missing = "https://example.org/missing.css"

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.complete(outcome_for(claim, missing_resources=(missing,)))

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
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.complete(outcome_for(claim, content_type="application/pdf"))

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
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)
    discovered_url = "https://example.org/next"

    assert claim is not None

    await task_repository.admit_discovered(claim, (discovered_url,))

    identity = identify_url(discovered_url)
    discovered = await task_repository.claim("archive-1", identity.url_key)

    assert discovered == TaskClaim(
        task=PageTask(
            archive_id="archive-1",
            url_key=identity.url_key,
            url=identity.navigation_url,
            depth=1,
        ),
        attempt_id="attempt-2",
        fence=1,
        lease_until=1_800_000_060.0,
    )


async def test_complete_rejects_a_stale_claim(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.complete(outcome_for(claim))


async def test_complete_rejects_a_changed_auth_generation(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    browser_auth: BrowserAuthStore,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)
    cookies = [
        BrowserCookie(
            name="session",
            value="first",
            domain="example.org",
            path="/",
            secure=True,
            httpOnly=True,
            sameSite="lax",
        )
    ]
    reference = await browser_auth.stage(seed_url, "request-1", cookies)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
            auth_import_id=reference,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await browser_auth.refresh("archive-1", 1, cookies)

    with pytest.raises(AuthGenerationChanged):
        await task_repository.complete(outcome_for(claim, auth_generation=1))


async def test_fail_marks_the_task_as_failed(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.fail(claim, "capture_failed", "capture failed")

    assert await task_repository.claim("archive-1", claim.task.url_key) is None


async def test_fail_persists_a_capture_failed_outcome(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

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
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.fail(claim, "capture_failed", "capture failed")


async def test_admit_discovered_respects_the_page_limit(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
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

    await task_repository.admit_discovered(
        claim,
        (
            "https://example.org/second",
            "https://example.org/third",
        ),
    )

    second = identify_url("https://example.org/second")
    third = identify_url("https://example.org/third")

    assert await task_repository.claim("archive-1", second.url_key) is not None
    assert await task_repository.claim("archive-1", third.url_key) is None


async def test_admit_discovered_ignores_out_of_scope_pages(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
            allowed_origins=("https://other.example",),
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.admit_discovered(
        claim,
        (
            "https://example.org/allowed",
            "https://other.example/allowed",
            "https://elsewhere.test/blocked",
        ),
    )

    allowed = identify_url("https://example.org/allowed")
    configured = identify_url("https://other.example/allowed")
    blocked = identify_url("https://elsewhere.test/blocked")

    assert await task_repository.claim("archive-1", allowed.url_key) is not None
    assert await task_repository.claim("archive-1", configured.url_key) is not None
    assert await task_repository.claim("archive-1", blocked.url_key) is None


async def test_admit_discovered_respects_the_maximum_depth(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=0,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.admit_discovered(claim, ("https://example.org/child",))

    child = identify_url("https://example.org/child")

    assert await task_repository.claim("archive-1", child.url_key) is None


async def test_admit_discovered_rejects_an_out_of_scope_redirect(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    with pytest.raises(OutOfScopeRedirect):
        await task_repository.admit_discovered(
            claim,
            (),
            final_url="https://other.example/landing",
            redirect_chain=("https://other.example/landing",),
        )


async def test_admit_discovered_rejects_a_stale_parent_claim(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.release(claim)

    with pytest.raises(TaskClaimLostError):
        await task_repository.admit_discovered(claim, ("https://example.org/next",))


async def test_wait_for_auth_blocks_only_the_claim(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    discovered_url = "https://example.org/next"
    identity = identify_url(seed_url)
    discovered = identify_url(discovered_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=2,
        )
    )

    parent = await task_repository.claim("archive-1", identity.url_key)

    assert parent is not None

    await task_repository.admit_discovered(parent, (discovered_url,))

    other_claim = await task_repository.claim("archive-1", discovered.url_key)

    assert parent is not None
    assert other_claim is not None

    await task_repository.wait_for_auth(
        parent,
        0,
        "auth_rejected",
        "authentication was rejected or expired (HTTP 401)",
    )

    assert await task_repository.claim("archive-1", identity.url_key) is None

    await task_repository.release(other_claim)

    assert await task_repository.claim("archive-1", discovered.url_key) is not None

    assert await archive_retrieval.read_auth_wait("archive-1") == AuthWait(
        archive_id="archive-1",
        seed_url=seed_url,
        auth_generation=0,
        pages=(AuthWaitPage(url=identity.navigation_url, reason_code="auth_rejected"),),
    )


async def test_wait_for_auth_persists_an_auth_blocked_outcome(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=1,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.wait_for_auth(claim, 0, "auth_rejected", "auth rejected")

    listing = await archive_retrieval.list_pages("archive-1", 10, None)

    assert listing.items == (
        ArchivePage(
            url=identity.navigation_url,
            status="WAITING_FOR_AUTH",
            error_code="auth_rejected",
            outcome_code="AUTH_BLOCKED",
        ),
    )


async def test_reactivate_waiting_requeues_the_blocked_page(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_retrieval: ArchiveRetrieval,
    outbox_repository: OutboxRepository,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=1,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.wait_for_auth(claim, 0, "auth_rejected", "auth rejected")
    await task_repository.reactivate_waiting("archive-1", 1)

    assert await task_repository.claim("archive-1", identity.url_key) is not None
    assert await archive_retrieval.read_auth_wait("archive-1") is None

    listing = await archive_retrieval.list_pages("archive-1", 10, None)

    assert listing.items[0].outcome_code is None

    message = await claim_outbox_message(outbox_repository, CAPTURE_PAGE_EVENT)

    assert json.loads(message.envelope)["payload"]["urlKey"] == identity.url_key


async def test_decline_waiting_fails_the_blocked_page(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=1,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.wait_for_auth(claim, 0, "auth_rejected", "auth rejected")
    await task_repository.decline_waiting(
        "archive-1",
        "auth_declined",
        "authentication renewal was declined by the client",
    )

    assert await task_repository.claim("archive-1", identity.url_key) is None
    assert await archive_retrieval.read_auth_wait("archive-1") is None

    listing = await archive_retrieval.list_pages("archive-1", 10, None)

    assert listing.items == (
        ArchivePage(
            url=identity.navigation_url,
            status="FAILED",
            error_code="auth_declined",
            outcome_code="AUTH_BLOCKED",
        ),
    )


async def test_shorter_path_requeues_a_skipped_descendant_without_recapturing(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    outbox_repository: OutboxRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    a_url = "https://example.org/a"
    b_url = "https://example.org/b"
    c_url = "https://example.org/c"
    d_url = "https://example.org/d"
    seed = identify_url(seed_url)
    a = identify_url(a_url)
    b = identify_url(b_url)
    c = identify_url(c_url)
    d = identify_url(d_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=3,
            max_pages=10,
        )
    )

    seed_claim = await task_repository.claim("archive-1", seed.url_key)

    assert seed_claim is not None

    await task_repository.admit_discovered(seed_claim, (a_url,))
    await task_repository.release(seed_claim)
    await drain_outbox(outbox_repository)

    a_claim = await task_repository.claim("archive-1", a.url_key)

    assert a_claim is not None

    await task_repository.admit_discovered(a_claim, (b_url,))
    await task_repository.complete(
        outcome_for(a_claim, snapshot_id="snapshot-a", discovered_urls=(b_url,))
    )
    await drain_outbox(outbox_repository)

    b_claim = await task_repository.claim("archive-1", b.url_key)

    assert b_claim is not None

    await task_repository.admit_discovered(b_claim, (c_url,))
    await task_repository.complete(
        outcome_for(b_claim, snapshot_id="snapshot-b", discovered_urls=(c_url,))
    )
    await drain_outbox(outbox_repository)

    c_claim = await task_repository.claim("archive-1", c.url_key)

    assert c_claim is not None

    await task_repository.admit_discovered(c_claim, (d_url,))
    await task_repository.complete(
        outcome_for(c_claim, snapshot_id="snapshot-c", discovered_urls=(d_url,))
    )
    await drain_outbox(outbox_repository)

    seed_claim = await task_repository.claim("archive-1", seed.url_key)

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
        capture_page_keys=(d.url_key,),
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
    b: URLIdentity,
    c: URLIdentity,
    d: URLIdentity,
    outbox_repository: OutboxRepository,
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


async def capture_page_keys(outbox_repository: OutboxRepository) -> tuple[str, ...]:
    keys: list[str] = []

    while True:
        message = await outbox_repository.claim(60.0)

        if message is None:
            return tuple(keys)

        envelope = json.loads(message.envelope)

        if envelope["type"] == CAPTURE_PAGE_EVENT:
            keys.append(envelope["payload"]["urlKey"])

        await outbox_repository.confirm(message)


async def drain_outbox(outbox_repository: OutboxRepository) -> None:
    while True:
        message = await outbox_repository.claim(60.0)

        if message is None:
            return

        await outbox_repository.confirm(message)


def outcome_for(
    claim: TaskClaim,
    *,
    snapshot_id: str = "snapshot-1",
    discovered_urls: tuple[str, ...] = (),
    content_type: str | None = None,
    missing_resources: tuple[str, ...] = (),
    auth_generation: int = 0,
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
            content_type=content_type,
            title="",
            captured_at=datetime(2027, 1, 15, 8, tzinfo=UTC),
            discovered_urls=discovered_urls,
        ),
        warc_artifacts=(WARC_ARTIFACT,),
        auth_generation=auth_generation,
        missing_resources=missing_resources,
    )
