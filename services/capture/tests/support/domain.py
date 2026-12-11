from domain.capture import URL, DeadLetter, DeadLetterStore, Task, TaskStore


class FakeDeadLetterStore(DeadLetterStore):
    def __init__(self) -> None:
        self.letters: dict[str, DeadLetter] = {}
        self.resolved: list[str] = []

    async def record(self, letter: DeadLetter) -> None:
        self.letters[letter.message_id] = letter

    async def find(self, message_id: str) -> DeadLetter | None:
        return self.letters.get(message_id)

    async def resolve(self, message_id: str) -> None:
        self.resolved.append(message_id)


class FakeTaskStore(TaskStore):
    def __init__(self) -> None:
        self.failed: list[tuple[str, URL]] = []

    async def find_by_page(self, archive_id: str, page_id: str) -> Task | None:
        return None

    async def fail_pending(
        self, archive_id: str, url: URL, reason_code: str, message: str
    ) -> None:
        self.failed.append((archive_id, url))
