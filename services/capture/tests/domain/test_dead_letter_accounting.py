import pytest

from application.capture.dead_letters import DeadLetterAccounting
from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import URL, DeadLetter, DeadLetterStore, TaskStore
from support.domain import FakeTaskStore, FakeDeadLetterStore


@pytest.fixture
def tasks() -> TaskStore:
    return FakeTaskStore()


@pytest.fixture
def ledger() -> DeadLetterStore:
    return FakeDeadLetterStore()


async def test_page_dead_letter_reconciles_with_existing_url_identity(
    tasks: FakeTaskStore,
    ledger: FakeDeadLetterStore,
) -> None:
    url = URL.of("https://example.org/page")

    letter = DeadLetter(
        message_id="message-1",
        message_type=CAPTURE_PAGE_EVENT,
        reason_code="RETRIES_EXHAUSTED",
        archive_id="archive-1",
        resource_id=url.key,
    )

    await DeadLetterAccounting(ledger, tasks).account(letter)

    assert tasks.failed == [("archive-1", url)]
