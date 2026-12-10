from __future__ import annotations

import asyncio

from application.capture.archive_decisions import ArchiveDecisionProcessor
from application.capture.archive_finalization import PendingManifestRecover
from application.capture.archive_preparation import ArchivePreparer
from application.capture.outbox import OutboxDispatcher
from application.capture.page_tasks import PageTaskProcessor
from application.capture.start_crawls import StartCrawlProcessor

CONSUMER_START_TIMEOUT_SECONDS = 10

SHUTDOWN_TIMEOUT_SECONDS = 35


class CaptureRuntime:
    """Runtime for the Capture worker and messaging tasks."""

    def __init__(
        self,
        page_processor: PageTaskProcessor,
        start_processor: StartCrawlProcessor,
        preparer: ArchivePreparer,
        decision_processor: ArchiveDecisionProcessor,
        dispatcher: OutboxDispatcher,
        pending_manifest_processor: PendingManifestRecover,
    ) -> None:
        self.page_processor = page_processor
        self.start_processor = start_processor
        self.preparer = preparer
        self.decision_processor = decision_processor
        self.dispatcher = dispatcher
        self.pending_manifest_processor = pending_manifest_processor

        self.consumer_task: asyncio.Task[None] | None = None
        self.start_consumer_task: asyncio.Task[None] | None = None
        self.preparation_task: asyncio.Task[None] | None = None
        self.decisions_task: asyncio.Task[None] | None = None
        self.dispatcher_task: asyncio.Task[None] | None = None
        self.manifest_finalization_task: asyncio.Task[None] | None = None

        self._ready = False

    @property
    def ready(self) -> bool:
        return self._ready

    async def start(self) -> None:
        try:
            self.preparation_task = asyncio.create_task(
                self.preparer.run(),
                name="capture-archive-preparer",
            )

            consumer_ready = asyncio.Event()
            self.consumer_task = asyncio.create_task(
                self.page_processor.run(ready=consumer_ready),
                name="capture-rabbitmq-consumer-supervisor",
            )

            await asyncio.wait_for(
                consumer_ready.wait(),
                timeout=CONSUMER_START_TIMEOUT_SECONDS,
            )

            start_ready = asyncio.Event()
            self.start_consumer_task = asyncio.create_task(
                self.start_processor.run(ready=start_ready),
                name="capture-start-crawl-consumer-supervisor",
            )

            await asyncio.wait_for(
                start_ready.wait(),
                timeout=CONSUMER_START_TIMEOUT_SECONDS,
            )

            decisions_ready = asyncio.Event()
            self.decisions_task = asyncio.create_task(
                self.decision_processor.run(ready=decisions_ready),
                name="capture-archive-decisions-supervisor",
            )

            await asyncio.wait_for(
                decisions_ready.wait(),
                timeout=CONSUMER_START_TIMEOUT_SECONDS,
            )

            self.dispatcher_task = asyncio.create_task(
                self.dispatcher.run(),
                name="capture-outbox-dispatcher",
            )

            self.manifest_finalization_task = asyncio.create_task(
                self.pending_manifest_processor.run(),
                name="capture-pending-manifest-finalizer",
            )

            self._ready = True
        except Exception:
            await self.stop()

            raise

    async def stop(self) -> None:
        self._ready = False

        self.page_processor.consumer.stop()
        self.start_processor.consumer.stop()
        self.decision_processor.publication_consumer.stop()
        self.decision_processor.compensation_consumer.stop()

        for task in (
            self.preparation_task,
            self.decisions_task,
            self.dispatcher_task,
            self.manifest_finalization_task,
        ):
            if task is not None and not task.done():
                task.cancel()

        tasks = [
            task
            for task in (
                self.consumer_task,
                self.start_consumer_task,
                self.preparation_task,
                self.decisions_task,
                self.dispatcher_task,
                self.manifest_finalization_task,
            )
            if task is not None and not task.done()
        ]

        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=SHUTDOWN_TIMEOUT_SECONDS)

            for task in pending:
                task.cancel()

            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

        self.consumer_task = None
        self.start_consumer_task = None
        self.preparation_task = None
        self.decisions_task = None
        self.dispatcher_task = None
        self.manifest_finalization_task = None

        self.consumer_supervisors = []
