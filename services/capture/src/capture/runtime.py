from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import aio_pika
import boto3
from aio_pika.abc import AbstractRobustConnection
from crawler.results import CaptureLimits

from adapters.artifacts.s3 import S3ArtifactStore
from adapters.messaging.rabbitmq.consumer import (
    RabbitMQCompensationDecisionConsumer,
    RabbitMQPageTaskConsumer,
    RabbitMQPublicationDecisionConsumer,
    RabbitMQStartCrawlConsumer,
)
from adapters.messaging.rabbitmq.publisher import RabbitMQMessagePublisher
from adapters.persistence.dynamodb.alloc import DynamoDBCaptureAllocator
from adapters.persistence.dynamodb.archive import DynamoDBArchiveCatalog
from adapters.persistence.dynamodb.browser_auth import DynamoDBBrowserAuthStore
from adapters.persistence.dynamodb.dead_letters import DynamoDBDeadLetterLedger
from adapters.persistence.dynamodb.finalize import DynamoDBArchiveFinalizationRepository
from adapters.persistence.dynamodb.host_limiter import DynamoDBHostRateLimiter
from adapters.persistence.dynamodb.outbox import DynamoDBOutbox
from adapters.persistence.dynamodb.publication import DynamoDBArchivePublicationRepository
from adapters.persistence.dynamodb.run import DynamoDBRunStarter
from adapters.persistence.dynamodb.task import DynamoDBTaskRepository
from application.capture import OutboxDispatcher
from application.capture.archive_decisions import ArchiveDecisionProcessor
from application.capture.archive_finalization import (
    ArchiveManifestFinalizer,
    PendingManifestProcessor,
)
from application.capture.archive_preparation import ArchivePackager
from application.capture.archive_retrieval import ArchiveRetrieval
from application.capture.auth_wait import AuthWaitService
from application.capture.dead_letters import DeadLetterAccounting
from application.capture.page_tasks import PageTaskProcessor
from application.capture.start_crawls import StartCrawlProcessor
from ports.browser_auth import BrowserAuthStore
from topology.tables import CAPTURE_TABLES

from .settings import CaptureSettings
from .supervisor import ConsumerSupervisor
from .worker import new_worker

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient
    from mypy_boto3_s3.client import S3Client

CONSUMER_START_TIMEOUT_SECONDS = 10

SHUTDOWN_TIMEOUT_SECONDS = 35


class CaptureRuntime:
    """Assembles and manages the Capture worker and messaging processes."""

    def __init__(self, settings: CaptureSettings) -> None:
        self.settings = settings

        self.dynamodb_client: DynamoDBClient | None = None
        self.s3_client: S3Client | None = None

        self.connection: AbstractRobustConnection | None = None
        self.publisher: RabbitMQMessagePublisher | None = None
        self.page_consumer: RabbitMQPageTaskConsumer | None = None
        self.start_consumer: RabbitMQStartCrawlConsumer | None = None
        self.publication_consumer: RabbitMQPublicationDecisionConsumer | None = None
        self.compensation_consumer: RabbitMQCompensationDecisionConsumer | None = None

        self.consumer_task: asyncio.Task[None] | None = None
        self.start_consumer_task: asyncio.Task[None] | None = None
        self.packaging_task: asyncio.Task[None] | None = None
        self.decisions_task: asyncio.Task[None] | None = None
        self.dispatcher_task: asyncio.Task[None] | None = None
        self.manifest_finalization_task: asyncio.Task[None] | None = None
        self.browser_auth_task: asyncio.Task[None] | None = None

        self.consumer_supervisors: list[ConsumerSupervisor] = []

        self._archive_retrieval: ArchiveRetrieval | None = None
        self._auth_wait: AuthWaitService | None = None
        self.browser_auth: BrowserAuthStore
        self.browser_auth_tasks: DynamoDBTaskRepository

        self._ready = False

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def archive_retrieval(self) -> ArchiveRetrieval:
        if self._archive_retrieval is None:
            raise RuntimeError("CaptureRuntime is not ready")

        return self._archive_retrieval

    @property
    def auth_wait(self) -> AuthWaitService:
        if self._auth_wait is None:
            raise RuntimeError("CaptureRuntime is not ready")

        return self._auth_wait

    async def start(self) -> None:
        try:
            session = boto3.Session(
                aws_access_key_id=self.settings.aws_access_key_id,
                aws_secret_access_key=self.settings.aws_secret_access_key,
            )

            self.dynamodb_client = session.client(
                "dynamodb",
                region_name=self.settings.aws_region,
                endpoint_url=self.settings.dynamodb_endpoint_url,
            )

            self.s3_client = session.client(
                "s3",
                region_name=self.settings.aws_region,
                endpoint_url=self.settings.s3_endpoint_url,
            )

            for table_name in CAPTURE_TABLES:
                await asyncio.to_thread(
                    self.dynamodb_client.describe_table,
                    TableName=table_name,
                )

            artifacts = S3ArtifactStore(
                client=self.s3_client,
                staging_root=Path(self.settings.artifact_directory),
            )

            catalog = DynamoDBArchiveCatalog(client=self.dynamodb_client)

            self._archive_retrieval = ArchiveRetrieval(
                catalog=catalog,
                artifacts=artifacts,
            )

            finalization_repository = DynamoDBArchiveFinalizationRepository(
                client=self.dynamodb_client,
            )

            finalizer = ArchiveManifestFinalizer(
                repository=finalization_repository,
                artifacts=artifacts,
            )

            task_repository = DynamoDBTaskRepository(
                client=self.dynamodb_client,
                lease_duration=self.settings.lease_duration,
                finalize=finalizer,
            )

            self.browser_auth = DynamoDBBrowserAuthStore(
                self.dynamodb_client, self.settings.browser_auth_key
            )
            self.browser_auth_tasks = task_repository

            dead_letter_accounting = DeadLetterAccounting(
                ledger=DynamoDBDeadLetterLedger(client=self.dynamodb_client),
                tasks=task_repository,
            )

            self._auth_wait = AuthWaitService(
                retrieval=self._archive_retrieval,
                tasks=task_repository,
            )

            allocator = DynamoDBCaptureAllocator(
                client=self.dynamodb_client,
                slot_count=self.settings.browser_slot_count,
                lease_duration=self.settings.lease_duration,
            )

            host_rate_limiter = DynamoDBHostRateLimiter(
                client=self.dynamodb_client,
                interval_seconds=self.settings.host_request_interval,
            )

            worker = new_worker(
                task_repository=task_repository,
                capture_allocator=allocator,
                host_rate_limiter=host_rate_limiter,
                artifacts=artifacts,
                auth_contexts=self.browser_auth,
                limits=CaptureLimits(
                    allow_private_networks=self.settings.allow_private_networks,
                ),
            )

            self.connection = cast(
                AbstractRobustConnection,
                await cast(Any, aio_pika).connect_robust(self.settings.rabbitmq_url),
            )

            self.publisher = RabbitMQMessagePublisher(self.connection)

            await self.publisher.start()

            publication_repository = DynamoDBArchivePublicationRepository(
                client=self.dynamodb_client,
            )

            self.packaging_task = asyncio.create_task(
                ArchivePackager(
                    repository=publication_repository,
                    artifacts=artifacts,
                    root=self.settings.packages_directory,
                    lease_duration=self.settings.outbox_lease_duration,
                    poll_interval=self.settings.outbox_poll_interval,
                ).run(),
                name="capture-archive-packager",
            )

            consumer_ready = asyncio.Event()

            self.page_consumer = RabbitMQPageTaskConsumer(
                self.connection,
                dead_letter_accounting,
            )

            processor = PageTaskProcessor(consumer=self.page_consumer, worker=worker)

            page_supervisor = ConsumerSupervisor(
                name="capture-rabbitmq-consumer",
                consume=processor.run,
            )
            self.consumer_supervisors.append(page_supervisor)

            self.consumer_task = asyncio.create_task(
                page_supervisor.run(ready=consumer_ready),
                name="capture-rabbitmq-consumer-supervisor",
            )

            await asyncio.wait_for(
                consumer_ready.wait(),
                timeout=CONSUMER_START_TIMEOUT_SECONDS,
            )

            start_ready = asyncio.Event()

            self.start_consumer = RabbitMQStartCrawlConsumer(
                self.connection,
                dead_letter_accounting,
            )

            start_processor = StartCrawlProcessor(
                consumer=self.start_consumer,
                starter=DynamoDBRunStarter(
                    client=self.dynamodb_client, browser_auth=self.browser_auth
                ),
            )

            start_supervisor = ConsumerSupervisor(
                name="capture-start-crawl-consumer",
                consume=start_processor.run,
            )
            self.consumer_supervisors.append(start_supervisor)

            self.start_consumer_task = asyncio.create_task(
                start_supervisor.run(ready=start_ready),
                name="capture-start-crawl-consumer-supervisor",
            )

            await asyncio.wait_for(
                start_ready.wait(),
                timeout=CONSUMER_START_TIMEOUT_SECONDS,
            )

            decisions_ready = asyncio.Event()

            self.publication_consumer = RabbitMQPublicationDecisionConsumer(
                self.connection,
                dead_letter_accounting,
            )
            self.compensation_consumer = RabbitMQCompensationDecisionConsumer(
                self.connection,
                dead_letter_accounting,
            )

            decision_processor = ArchiveDecisionProcessor(
                repository=publication_repository,
                artifacts=artifacts,
                publication_consumer=self.publication_consumer,
                compensation_consumer=self.compensation_consumer,
            )

            decisions_supervisor = ConsumerSupervisor(
                name="capture-archive-decisions",
                consume=decision_processor.run,
            )
            self.consumer_supervisors.append(decisions_supervisor)

            self.decisions_task = asyncio.create_task(
                decisions_supervisor.run(ready=decisions_ready),
                name="capture-archive-decisions-supervisor",
            )

            await asyncio.wait_for(
                decisions_ready.wait(),
                timeout=CONSUMER_START_TIMEOUT_SECONDS,
            )

            dispatcher = OutboxDispatcher(
                outbox=DynamoDBOutbox(client=self.dynamodb_client),
                publisher=self.publisher,
                lease_duration=self.settings.outbox_lease_duration,
                retry_delay=self.settings.outbox_retry_delay,
                poll_interval=self.settings.outbox_poll_interval,
            )

            self.dispatcher_task = asyncio.create_task(
                dispatcher.run(),
                name="capture-outbox-dispatcher",
            )

            pending_manifest_processor = PendingManifestProcessor(
                repository=finalization_repository,
                finalizer=finalizer,
                poll_interval=self.settings.outbox_poll_interval,
            )

            self.manifest_finalization_task = asyncio.create_task(
                pending_manifest_processor.run(),
                name="capture-pending-manifest-finalizer",
            )

            if self.settings.browser_auth_token:
                self.browser_auth_task = asyncio.create_task(
                    self.browser_auth.reconcile(task_repository.reactivate_waiting),
                    name="capture-browser-auth-reconciler",
                )

            self._ready = True
        except Exception:
            await self.stop()
            raise

    async def stop(self) -> None:
        self._ready = False

        self._archive_retrieval = None
        self._auth_wait = None

        if self.page_consumer is not None:
            self.page_consumer.stop()

        if self.start_consumer is not None:
            self.start_consumer.stop()

        if self.publication_consumer is not None:
            self.publication_consumer.stop()

        if self.compensation_consumer is not None:
            self.compensation_consumer.stop()

        for supervisor in self.consumer_supervisors:
            supervisor.stop()

        for task in (
            self.packaging_task,
            self.decisions_task,
            self.dispatcher_task,
            self.manifest_finalization_task,
            self.browser_auth_task,
        ):
            if task is not None and not task.done():
                task.cancel()

        tasks = [
            task
            for task in (
                self.consumer_task,
                self.start_consumer_task,
                self.packaging_task,
                self.decisions_task,
                self.dispatcher_task,
                self.manifest_finalization_task,
                self.browser_auth_task,
            )
            if task is not None and not task.done()
        ]

        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=SHUTDOWN_TIMEOUT_SECONDS)

            for task in pending:
                task.cancel()

            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

        self.page_consumer = None
        self.start_consumer = None
        self.publication_consumer = None
        self.compensation_consumer = None

        self.consumer_task = None
        self.start_consumer_task = None
        self.packaging_task = None
        self.decisions_task = None
        self.dispatcher_task = None
        self.manifest_finalization_task = None
        self.browser_auth_task = None

        self.consumer_supervisors = []

        try:
            if self.publisher is not None:
                await self.publisher.close()
                self.publisher = None
        finally:
            try:
                if self.connection is not None:
                    await self.connection.close()
                    self.connection = None
            finally:
                try:
                    if self.s3_client is not None:
                        self.s3_client.close()
                        self.s3_client = None
                finally:
                    if self.dynamodb_client is not None:
                        self.dynamodb_client.close()
                        self.dynamodb_client = None
