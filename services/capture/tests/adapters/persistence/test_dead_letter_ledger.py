from dataclasses import replace

import pytest

from adapters.persistence.dynamodb.dead_letters import DynamoDBDeadLetterLedger
from application.capture.dead_letters import DeadLetterAccounting
from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import (
    URL,
    StartCrawl,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.dead_letter import (
    DEAD_LETTER_RECONCILED,
    REASON_INVALID_MESSAGE,
    REASON_RETRIES_EXHAUSTED,
    DeadLetter,
)
from domain.capture.task import TaskStore

pytestmark = pytest.mark.integration


async def test_repeated_dead_letter_keeps_the_first_record(
    dead_letter_ledger: DynamoDBDeadLetterLedger,
) -> None:
    letter = DeadLetter(
        message_id="message-1",
        message_type=CAPTURE_PAGE_EVENT,
        reason_code=REASON_INVALID_MESSAGE,
    )

    await dead_letter_ledger.record(letter)
    await dead_letter_ledger.record(replace(letter, reason_code=REASON_RETRIES_EXHAUSTED))

    assert await dead_letter_ledger.find(letter.message_id) == letter


async def test_resolved_dead_letter_records_reconciliation(
    dead_letter_ledger: DynamoDBDeadLetterLedger,
) -> None:
    letter = DeadLetter(
        message_id="message-1",
        message_type=CAPTURE_PAGE_EVENT,
        reason_code=REASON_INVALID_MESSAGE,
    )

    await dead_letter_ledger.record(letter)
    await dead_letter_ledger.resolve(letter.message_id)

    assert await dead_letter_ledger.find(letter.message_id) == replace(
        letter,
        status=DEAD_LETTER_RECONCILED,
    )


async def test_dead_lettered_page_task_is_closed(
    dead_letter_ledger: DynamoDBDeadLetterLedger,
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
) -> None:
    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    identity = URL.of("https://example.org/")

    accounting = DeadLetterAccounting(
        ledger=dead_letter_ledger,
        tasks=task_repository,
    )

    await accounting.account(
        DeadLetter(
            message_id="message-1",
            message_type=CAPTURE_PAGE_EVENT,
            reason_code=REASON_RETRIES_EXHAUSTED,
            archive_id="archive-1",
            resource_id=identity.url_key,
        )
    )

    assert await task_repository.claim("archive-1", identity.url_key) is None


async def test_repeated_dead_letter_keeps_page_task_failed(
    dead_letter_ledger: DynamoDBDeadLetterLedger,
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
) -> None:
    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    identity = URL.of("https://example.org/")

    accounting = DeadLetterAccounting(
        ledger=dead_letter_ledger,
        tasks=task_repository,
    )
    letter = DeadLetter(
        message_id="message-1",
        message_type=CAPTURE_PAGE_EVENT,
        reason_code=REASON_RETRIES_EXHAUSTED,
        archive_id="archive-1",
        resource_id=identity.url_key,
    )

    await accounting.account(letter)
    await accounting.account(replace(letter, reason_code=REASON_INVALID_MESSAGE))

    assert await task_repository.claim("archive-1", identity.url_key) is None
