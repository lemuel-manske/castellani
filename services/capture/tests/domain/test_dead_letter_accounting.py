import pytest

from application.capture.dead_letters import DeadLetterAccounting
from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import URL, DeadLetter, DeadLetterStore, TaskStore


class Ledger(DeadLetterStore):
    def __init__(self) -> None:
        self.letters: dict[str, DeadLetter] = {}
        self.resolved: list[str] = []

    async def record(self, letter: DeadLetter) -> None:
        self.letters[letter.message_id] = letter

    async def find(self, message_id: str) -> DeadLetter | None:
        return self.letters.get(message_id)

    async def resolve(self, message_id: str) -> None:
        self.resolved.append(message_id)


class Tasks(TaskStore):
    def __init__(self) -> None:
        self.failed: list[tuple[str, URL]] = []

    async def fail_pending(
        self, archive_id: str, url: URL, reason_code: str, message: str
    ) -> None:
        self.failed.append((archive_id, url))


@pytest.fixture
def tasks() -> Tasks:
    return Tasks()


@pytest.fixture
def ledger() -> Ledger:
    return Ledger()


async def test_page_dead_letter_reconciles_with_existing_url_identity(
    tasks: Tasks, ledger: Ledger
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
