import pytest
from support.domain import FakeDeadLetterStore, FakeTaskStore

from application.capture.dead_letters import DeadLetterAccounting
from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import Address, DeadLetter, DeadLetterStore, Page, TaskStore


@pytest.fixture
def tasks() -> TaskStore:
    return FakeTaskStore()


@pytest.fixture
def ledger() -> DeadLetterStore:
    return FakeDeadLetterStore()


async def test_page_dead_letter_reconciles_with_page_identity(
    tasks: FakeTaskStore,
    ledger: FakeDeadLetterStore,
) -> None:
    page = Page(Address.of("https://example.org/page"))

    letter = DeadLetter(
        message_id="message-1",
        message_type=CAPTURE_PAGE_EVENT,
        reason_code="RETRIES_EXHAUSTED",
        archive_id="archive-1",
        resource_id=str(page.id),
    )

    await DeadLetterAccounting(ledger, tasks).account(letter)

    assert tasks.failed == [("archive-1", page.id)]
