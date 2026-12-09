from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import (
    URL,
    DeadLetter,
    DeadLetterStore,
    TaskStore,
)


class DeadLetterAccounting:
    """Secures business ownership before a message reaches the transport DLQ."""

    def __init__(
        self,
        ledger: DeadLetterStore,
        tasks: TaskStore,
    ) -> None:
        self.ledger = ledger
        self.tasks = tasks

    async def account(self, letter: DeadLetter) -> None:
        async def do_reconcile() -> None:
            if letter.message_type != CAPTURE_PAGE_EVENT:
                return

            if letter.archive_run_id is None or letter.resource_id is None:
                return

            url = URL.of(letter.resource_id)

            await self.tasks.fail_pending(
                letter.archive_run_id,
                url,
                letter.reason_code,
                "page task was dead-lettered",
            )

        await self.ledger.record(letter)

        await do_reconcile()

        await self.ledger.resolve(letter.message_id)
