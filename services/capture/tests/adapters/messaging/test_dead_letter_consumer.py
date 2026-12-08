import pytest
from fixtures.capture_page_deliveries import (
    CapturePageDeliveries,
    PageTaskQueueSnapshot,
)

from adapters.persistence.dynamodb.dead_letters import DynamoDBDeadLetterLedger
from application.capture.dead_letters import DeadLetterAccounting
from contracts.envelope import Envelope
from contracts.messages import CAPTURE_PAGE_EVENT, CapturePagePayload
from domain.capture import (
    URL,
    Crawl,
    capture_page_message_id,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.dead_letter import (
    DEAD_LETTER_PENDING,
    DEAD_LETTER_RECONCILED,
    REASON_RETRIES_EXHAUSTED,
    DeadLetter,
)
from domain.capture.task import TaskStore

pytestmark = pytest.mark.integration


async def test_dead_letter_is_accounted_before_transport_ack(
    page_tasks: CapturePageDeliveries,
    dead_letter_ledger: DynamoDBDeadLetterLedger,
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

    identity = URL.of("https://example.org/")
    message_id = capture_page_message_id("archive-1", identity.cannon_url)
    envelope = capture_page_envelope(message_id, "archive-1", identity.cannon_url)

    message = await page_tasks.deliver(
        envelope,
        DeadLetterAccounting(dead_letter_ledger, task_repository),
    )

    await message.dead_letter(REASON_RETRIES_EXHAUSTED)

    snapshot = await page_tasks.snapshot()

    assert snapshot == PageTaskQueueSnapshot(page_messages=[], dead_letters=[envelope])

    assert await dead_letter_ledger.find(message_id) == DeadLetter(
        message_id=message_id,
        message_type=CAPTURE_PAGE_EVENT,
        reason_code=REASON_RETRIES_EXHAUSTED,
        correlation_id="archive-1",
        archive_id="archive-1",
        resource_id=identity.cannon_url,
        status=DEAD_LETTER_RECONCILED,
    )


async def test_failed_accounting_requeues_without_dead_lettering(
    page_tasks: CapturePageDeliveries,
    dead_letter_ledger: DynamoDBDeadLetterLedger,
    task_repository: TaskStore,
) -> None:
    identity = URL.of("https://example.org/")
    envelope = capture_page_envelope("message-1", "archive-1", identity.cannon_url)

    message = await page_tasks.deliver(
        envelope,
        DeadLetterAccounting(dead_letter_ledger, task_repository),
    )

    await message.dead_letter(REASON_RETRIES_EXHAUSTED)

    snapshot = await page_tasks.snapshot()

    assert snapshot == PageTaskQueueSnapshot(page_messages=[envelope], dead_letters=[])

    assert await dead_letter_ledger.find("message-1") == DeadLetter(
        message_id="message-1",
        message_type=CAPTURE_PAGE_EVENT,
        reason_code=REASON_RETRIES_EXHAUSTED,
        correlation_id="archive-1",
        archive_id="archive-1",
        resource_id=identity.cannon_url,
        status=DEAD_LETTER_PENDING,
    )


def capture_page_envelope(
    message_id: str,
    archive_id: str,
    url_key: str,
) -> Envelope[CapturePagePayload]:
    return {
        "messageId": message_id,
        "correlationId": archive_id,
        "type": CAPTURE_PAGE_EVENT,
        "version": 1,
        "occurredAt": "2026-01-01T00:00:00Z",
        "payload": {
            "archiveId": archive_id,
            "urlKey": url_key,
        },
    }
