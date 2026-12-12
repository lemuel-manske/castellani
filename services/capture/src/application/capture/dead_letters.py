from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import (
    DeadLetter,
    DeadLetterStore,
    TaskStore,
)
from domain.capture.page import page_id_from_key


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

            if letter.archive_id is None or letter.resource_id is None:
                return

            page_id = page_id_from_key(letter.resource_id)

            await self.tasks.fail_pending(
                letter.archive_id,
                page_id,
                letter.reason_code,
                "page task was dead-lettered",
            )

        await self.ledger.record(letter)

        await do_reconcile()

        await self.ledger.resolve(letter.message_id)
