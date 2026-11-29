import json
from dataclasses import replace
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock
from support.fn import claim_outbox_message

from adapters.persistence.dynamodb.queries.task import (
    query_waiting_tasks,
    read_frontier,
    read_run,
)
from adapters.persistence.dynamodb.values import (
    number_from_item,
    optional_number,
    optional_string,
)
from contracts.messages import CAPTURE_PAGE_EVENT, PAGE_CAPTURED_EVENT
from domain.capture import (
    ADMISSION_CLOSED,
    TASK_FAILED,
    ArtifactReference,
    AuthGenerationChanged,
    CaptureOutcome,
    OutOfScopeRedirect,
    PageCapture,
    PageTask,
    StartCrawl,
    TaskClaim,
    TaskClaimLostError,
    identify_url,
)
from ports.capture import CrawlStarter, OutboxRepository, TaskRepository
from ports.login import SessionStore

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
    session_store: SessionStore,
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

    await session_store.reserve_generation("archive-1")

    with pytest.raises(AuthGenerationChanged):
        await task_repository.complete(outcome_for(claim))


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
    dynamodb: DynamoDBClient,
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

    claim = await task_repository.claim("archive-1", identity.url_key)
    other_claim = await task_repository.claim("archive-1", discovered.url_key)

    assert claim is not None
    assert other_claim is not None

    await task_repository.wait_for_auth(
        claim,
        0,
        "auth_rejected",
        "authentication was rejected or expired (HTTP 401)",
    )

    assert await task_repository.claim("archive-1", identity.url_key) is None

    await task_repository.release(other_claim)

    assert await task_repository.claim("archive-1", discovered.url_key) is not None

    run = read_run(dynamodb, "archive-1")

    assert run is not None
    assert number_from_item(run, "outstandingPages", "capture run") == 2
    assert optional_number(run, "failedPages") is None

    waiting = query_waiting_tasks(dynamodb, "archive-1")

    assert len(waiting) == 1
    assert waiting[0][0] == identity.url_key
    assert waiting[0][5] == "auth_rejected"


async def test_reactivate_waiting_requeues_the_blocked_page(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    dynamodb: DynamoDBClient,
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
    assert query_waiting_tasks(dynamodb, "archive-1") == ()

    run = read_run(dynamodb, "archive-1")

    assert run is not None
    assert number_from_item(run, "outstandingPages", "capture run") == 1
    assert optional_number(run, "failedPages") is None

    message = await claim_outbox_message(outbox_repository, CAPTURE_PAGE_EVENT)

    assert json.loads(message.envelope)["payload"]["urlKey"] == identity.url_key


async def test_decline_waiting_fails_the_blocked_page_and_closes_the_run(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    dynamodb: DynamoDBClient,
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
    assert query_waiting_tasks(dynamodb, "archive-1") == ()

    run = read_run(dynamodb, "archive-1")

    assert run is not None
    assert optional_string(run, "admission") == ADMISSION_CLOSED
    assert number_from_item(run, "outstandingPages", "capture run") == 0
    assert number_from_item(run, "failedPages", "capture run") == 1

    frontier = read_frontier(dynamodb, "archive-1", identity.url_key)

    assert frontier is not None
    assert optional_string(frontier, "state") == TASK_FAILED
    assert optional_string(frontier, "failureReason") == "auth_declined"
    assert (
        optional_string(frontier, "failureMessage")
        == "authentication renewal was declined by the client"
    )


def outcome_for(claim: TaskClaim) -> CaptureOutcome:
    return CaptureOutcome(
        archive_id=claim.task.archive_id,
        url_key=claim.task.url_key,
        attempt_id=claim.attempt_id,
        fence=claim.fence,
        snapshot_id="snapshot-1",
        capture=PageCapture(
            requested_url=claim.task.url,
            final_url=claim.task.url,
            redirect_chain=(),
            status_code=None,
            content_type=None,
            title="",
            captured_at=datetime(2027, 1, 15, 8, tzinfo=UTC),
            discovered_urls=(),
        ),
        warc_artifacts=(WARC_ARTIFACT,),
    )
