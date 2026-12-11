import asyncio

from application.capture.ports.messaging import (
    ArchiveCompensationConsumer,
    ArchiveCompensationMessage,
    ArchivePublicationConsumer,
    ArchivePublicationMessage,
)
from domain.capture import (
    ARCHIVE_COMPENSATED,
    REASON_INVALID_DECISION,
    REASON_RETRIES_EXHAUSTED,
    ArchiveDecision,
    ArchiveStore,
    InvalidArchiveDecision,
    WACZStore,
)
from utils.time import fromtimestamp


class ArchiveDecisionProcessor:
    """Applies Coordinator decisions to durable Capture facts."""

    def __init__(
        self,
        archives: ArchiveStore,
        artifacts: WACZStore,
        publication_consumer: ArchivePublicationConsumer,
        compensation_consumer: ArchiveCompensationConsumer,
    ) -> None:
        self.archives = archives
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

        try:
            archive = await self.archives.get(message.archive_id)

            if archive is None:
                raise InvalidArchiveDecision(f"unknown archive: {message.archive_id}")

            decided = archive.apply_decision(
                ArchiveDecision(
                    kind="ACCEPT",
                    occurred_at=fromtimestamp(message.occurred_at),
                    version=message.decision_version,
                    package_digest=message.package_digest,
                )
            )

            if decided is not archive:
                await self.archives.save(decided, expected_revision=archive.revision)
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

        try:
            archive = await self.archives.get(message.archive_id)

            if archive is None:
                raise InvalidArchiveDecision(f"unknown archive: {message.archive_id}")

            compensating = archive.apply_decision(
                ArchiveDecision(
                    kind="COMPENSATE",
                    occurred_at=fromtimestamp(message.occurred_at),
                    version=message.decision_version,
                    reason_code=message.reason_code,
                )
            )

            if compensating is not archive:
                await self.archives.save(compensating, expected_revision=archive.revision)

                compensating = compensating.without_events()
        except InvalidArchiveDecision:
            await message.dead_letter(REASON_INVALID_DECISION)

            return
        except Exception:
            await message.reject()

            return

        if compensating.state == ARCHIVE_COMPENSATED:
            await message.ack()
            return

        try:
            await self.artifacts.delete(message.archive_id)

            compensated = compensating.complete_compensation(message.decision_version)

            await self.archives.save(compensated, expected_revision=compensating.revision)
        except InvalidArchiveDecision:
            await message.dead_letter(REASON_INVALID_DECISION)
        except Exception:
            await message.reject()
        else:
            await message.ack()

    async def _consume_publications(self, ready: asyncio.Event) -> None:
        async for message in self.publication_consumer.messages(ready=ready):
            await self.process_publication(message)

        raise RuntimeError("publication decision consumer exited")

    async def _consume_compensations(self, ready: asyncio.Event) -> None:
        async for message in self.compensation_consumer.messages(ready=ready):
            await self.process_compensation(message)

        raise RuntimeError("compensation decision consumer exited")
