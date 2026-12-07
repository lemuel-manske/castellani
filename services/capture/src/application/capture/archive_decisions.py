import asyncio

from application.capture.ports.messaging import (
    ArchiveCompensationConsumer,
    ArchiveCompensationMessage,
    ArchivePublicationConsumer,
    ArchivePublicationMessage,
)
from domain.capture import (
    CompensationDecision,
    InvalidArchiveDecision,
    PublicationDecision,
)
from domain.capture.dead_letter import (
    REASON_INVALID_DECISION,
    REASON_RETRIES_EXHAUSTED,
)
from domain.capture.package import ArchiveDecisionStore, ArchivePublicationStore

from .types import Processor


class ArchiveDecisionProcessor(Processor):
    """Applies Coordinator decisions to durable Capture facts."""

    def __init__(
        self,
        repository: ArchivePublicationStore,
        artifacts: ArchiveDecisionStore,
        publication_consumer: ArchivePublicationConsumer,
        compensation_consumer: ArchiveCompensationConsumer,
    ) -> None:
        self.repository = repository
        self.artifacts = artifacts
        self.publication_consumer = publication_consumer
        self.compensation_consumer = compensation_consumer

    async def run(self, ready: asyncio.Event | None = None) -> None:
        publication_ready = asyncio.Event()
        compensation_ready = asyncio.Event()

        async def signal_ready(event: asyncio.Event) -> None:
            await publication_ready.wait()
            await compensation_ready.wait()
            event.set()

        async with asyncio.TaskGroup() as group:
            group.create_task(
                self._consume_publications(publication_ready),
                name="capture-publication-decisions",
            )
            group.create_task(
                self._consume_compensations(compensation_ready),
                name="capture-compensation-decisions",
            )

            if ready is not None:
                group.create_task(signal_ready(ready), name="capture-decisions-ready")

    async def process_publication(self, message: ArchivePublicationMessage) -> None:
        if message.retry_exhausted or message.correlation_id != message.archive_id:
            reason = (
                REASON_RETRIES_EXHAUSTED if message.retry_exhausted else REASON_INVALID_DECISION
            )

            await message.dead_letter(reason)

            return

        decision = PublicationDecision(
            archive_id=message.archive_id,
            correlation_id=message.correlation_id,
            decision_version=message.decision_version,
            package_digest=message.package_digest,
            occurred_at=message.occurred_at,
        )

        try:
            await self.repository.accept_publication(decision)
        except InvalidArchiveDecision:
            await message.dead_letter(REASON_INVALID_DECISION)
        except Exception:
            await message.reject()
        else:
            await message.ack()

    async def process_compensation(self, message: ArchiveCompensationMessage) -> None:
        if message.retry_exhausted or message.correlation_id != message.archive_id:
            reason = (
                REASON_RETRIES_EXHAUSTED if message.retry_exhausted else REASON_INVALID_DECISION
            )

            await message.dead_letter(reason)

            return

        decision = CompensationDecision(
            archive_id=message.archive_id,
            correlation_id=message.correlation_id,
            decision_version=message.decision_version,
            reason_code=message.reason_code,
            occurred_at=message.occurred_at,
        )

        try:
            await self.repository.begin_compensation(decision)
        except InvalidArchiveDecision:
            await message.dead_letter(REASON_INVALID_DECISION)

            return
        except Exception:
            await message.reject()

            return

        try:
            await self.artifacts.delete_archive_objects(decision.archive_id)
            await self.repository.complete_compensation(decision)
        except InvalidArchiveDecision:
            await message.dead_letter(REASON_INVALID_DECISION)
        except Exception:
            await message.reject()
        else:
            await message.ack()

    async def _consume_publications(self, ready: asyncio.Event) -> None:
        async for message in self.publication_consumer.messages(ready=ready):
            await self.process_publication(message)

    async def _consume_compensations(self, ready: asyncio.Event) -> None:
        async for message in self.compensation_consumer.messages(ready=ready):
            await self.process_compensation(message)
