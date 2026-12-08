from collections.abc import AsyncIterator, Iterator

import aio_pika
import boto3
from aio_pika.abc import AbstractRobustConnection
from crawler.results import CaptureLimits
from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)
from mypy_boto3_dynamodb.client import DynamoDBClient
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3 import (
    S3AttemptStore,
    S3DecisionArtifacts,
    S3ManifestArtifacts,
    S3PackageArtifacts,
    S3WACZArtifacts,
)
from adapters.messaging.rabbitmq.consumer import (
    RabbitMQCompensationDecisionConsumer,
    RabbitMQPageTaskConsumer,
    RabbitMQPublicationDecisionConsumer,
    RabbitMQStartCrawlConsumer,
)
from adapters.messaging.rabbitmq.publisher import RabbitMQMessagePublisher
from adapters.persistence.dynamodb.alloc import DynamoDBCaptureAllocator
from adapters.persistence.dynamodb.archive import DynamoDBArchiveCatalog
from adapters.persistence.dynamodb.dead_letters import DynamoDBDeadLetterLedger
from adapters.persistence.dynamodb.discovery import DynamoDBDiscoveryStore
from adapters.persistence.dynamodb.finalize import DynamoDBArchiveFinalizationRepository
from adapters.persistence.dynamodb.host_limiter import DynamoDBHostRateLimiter
from adapters.persistence.dynamodb.outbox import DynamoDBOutbox
from adapters.persistence.dynamodb.publication import DynamoDBArchivePublicationRepository
from adapters.persistence.dynamodb.run import DynamoDBCrawlStarter
from adapters.persistence.dynamodb.task import DynamoDBTaskRepository
from application.capture.archive_decisions import ArchiveDecisionProcessor
from application.capture.archive_finalization import (
    ArchiveManifestFinalizer,
    PendingManifestRecover,
)
from application.capture.archive_preparation import ArchivePackager
from application.capture.archive_retrieval import ArchiveRetrieval
from application.capture.dead_letters import DeadLetterAccounting
from application.capture.outbox import OutboxDispatcher
from application.capture.page_tasks import PageTaskProcessor
from application.capture.ports.messaging import (
    ArchiveCompensationConsumer,
    ArchivePublicationConsumer,
    MessagePublisher,
    PageTaskConsumer,
    StartCrawlConsumer,
)
from application.capture.ports.runtime import CrawlFinalizer, HostRateLimiter
from application.capture.ports.worker import CaptureRunner
from application.capture.start_crawls import StartCrawlProcessor
from capture.settings import CaptureSettings
from capture.worker import new_worker
from domain.capture.allocation import CaptureReservationStore
from domain.capture.archive import ArchiveCatalogStore
from domain.capture.capture import CaptureAttemptStore
from domain.capture.crawl import CrawlStarterStore, DiscoveryStore
from domain.capture.dead_letter import DeadLetterStore
from domain.capture.discovery import DiscoveryPlanner
from domain.capture.manifest import ManifestArtifactsStore, ManifestRepositoryStore
from domain.capture.outbox import OutboxStore
from domain.capture.package import (
    ArchiveDecisionStore,
    ArchivePublicationStore,
    PackageArtifactsStore,
)
from domain.capture.task import TaskStore
import domain.capture.wacz


class MessagingProvider(Provider):
    scope = Scope.APP

    @provide
    async def connection(
        self,
        settings: CaptureSettings,
    ) -> AsyncIterator[AbstractRobustConnection]:
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)

        try:
            yield connection
        finally:
            await connection.close()

    @provide
    async def publisher(
        self,
        connection: AbstractRobustConnection,
    ) -> AsyncIterator[MessagePublisher]:
        publisher = RabbitMQMessagePublisher(connection)

        try:
            await publisher.start()

            yield publisher
        finally:
            await publisher.close()

    @provide
    def page_consumer(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> PageTaskConsumer:
        return RabbitMQPageTaskConsumer(connection, accounting)

    @provide
    def start_consumer(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> StartCrawlConsumer:
        return RabbitMQStartCrawlConsumer(connection, accounting)

    @provide
    def publication_consumer(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> ArchivePublicationConsumer:
        return RabbitMQPublicationDecisionConsumer(connection, accounting)

    @provide
    def compensation_consumer(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> ArchiveCompensationConsumer:
        return RabbitMQCompensationDecisionConsumer(connection, accounting)


class ArtifactsProvider(Provider):
    scope = Scope.APP

    @provide
    def client(self, settings: CaptureSettings) -> Iterator[S3Client]:
        session = boto3.Session(
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
        )

        client = session.client(
            "s3",
            region_name=settings.aws_region,
            endpoint_url=settings.s3_endpoint_url,
        )

        try:
            yield client
        finally:
            client.close()

    @provide
    def attempt_store(self, client: S3Client, settings: CaptureSettings) -> CaptureAttemptStore:
        return S3AttemptStore(
            client=client,
            staging_root=settings.artifact_directory,
        )

    @provide
    def decision_artifacts(self, client: S3Client) -> ArchiveDecisionStore:
        return S3DecisionArtifacts(client=client)

    @provide
    def manifest_artifacts(self, client: S3Client) -> ManifestArtifactsStore:
        return S3ManifestArtifacts(client=client)

    @provide
    def package_artifacts(self, client: S3Client) -> PackageArtifactsStore:
        return S3PackageArtifacts(client=client)

    @provide
    def wacz_artifacts(self, client: S3Client) -> domain.capture.wacz.WACZArtifactsStore:
        return S3WACZArtifacts(client=client)


class PersistenceProvider(Provider):
    scope = Scope.APP

    @provide
    def client(self, settings: CaptureSettings) -> Iterator[DynamoDBClient]:
        session = boto3.Session(
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
        )

        client = session.client(
            "dynamodb",
            region_name=settings.aws_region,
            endpoint_url=settings.dynamodb_endpoint_url,
        )

        try:
            yield client
        finally:
            client.close()

    @provide
    def catalog(self, client: DynamoDBClient) -> ArchiveCatalogStore:
        return DynamoDBArchiveCatalog(client=client)

    @provide
    def finalization_repository(self, client: DynamoDBClient) -> ManifestRepositoryStore:
        return DynamoDBArchiveFinalizationRepository(client=client)

    @provide
    def publication_repository(self, client: DynamoDBClient) -> ArchivePublicationStore:
        return DynamoDBArchivePublicationRepository(client=client)

    @provide
    def discovery_store(self, client: DynamoDBClient) -> DiscoveryStore:
        return DynamoDBDiscoveryStore(client)

    @provide
    def discovery_planner(self, pages: DiscoveryStore) -> DiscoveryPlanner:
        return DiscoveryPlanner(pages)

    @provide
    def task_repository(
        self,
        client: DynamoDBClient,
        settings: CaptureSettings,
        finalizer: CrawlFinalizer,
        discovery: DiscoveryPlanner,
    ) -> TaskStore:
        return DynamoDBTaskRepository(
            client=client,
            lease_duration=settings.lease_duration,
            discovery=discovery,
            finalize=finalizer,
        )

    @provide
    def allocator(self, client: DynamoDBClient, settings: CaptureSettings) -> CaptureReservationStore:
        return DynamoDBCaptureAllocator(
            client=client,
            slot_count=settings.browser_slot_count,
            lease_duration=settings.lease_duration,
        )

    @provide
    def dead_letter_ledger(self, client: DynamoDBClient) -> DeadLetterStore:
        return DynamoDBDeadLetterLedger(client=client)

    @provide
    def host_rate_limiter(
        self,
        client: DynamoDBClient,
        settings: CaptureSettings,
    ) -> HostRateLimiter:
        return DynamoDBHostRateLimiter(
            client=client,
            interval_seconds=settings.host_request_interval,
        )

    @provide
    def outbox(self, client: DynamoDBClient) -> OutboxStore:
        return DynamoDBOutbox(client=client)

    @provide
    def crawl_starter(self, client: DynamoDBClient) -> CrawlStarterStore:
        return DynamoDBCrawlStarter(client=client)


class ApplicationProvider(Provider):
    scope = Scope.APP

    finalizer = provide(ArchiveManifestFinalizer, provides=CrawlFinalizer)
    dead_letter_accounting = provide(DeadLetterAccounting)
    archive_retrieval = provide(ArchiveRetrieval)
    page_processor = provide(PageTaskProcessor)
    start_processor = provide(StartCrawlProcessor)
    decision_processor = provide(ArchiveDecisionProcessor)

    @provide
    def worker(
        self,
        settings: CaptureSettings,
        tasks: TaskStore,
        allocator: CaptureReservationStore,
        host_rate_limiter: HostRateLimiter,
        artifacts: CaptureAttemptStore,
    ) -> CaptureRunner:
        return new_worker(
            task_repository=tasks,
            capture_allocator=allocator,
            host_rate_limiter=host_rate_limiter,
            artifacts=artifacts,
            limits=CaptureLimits(allow_private_networks=settings.allow_private_networks),
        )

    @provide
    def packager(
        self,
        settings: CaptureSettings,
        repository: ArchivePublicationStore,
        artifacts: PackageArtifactsStore,
        manifests: ManifestArtifactsStore,
    ) -> ArchivePackager:
        return ArchivePackager(
            repository=repository,
            artifacts=artifacts,
            manifests=manifests,
            root=settings.packages_directory,
            lease_duration=settings.outbox_lease_duration,
            poll_interval=settings.outbox_poll_interval,
        )

    @provide
    def dispatcher(
        self,
        settings: CaptureSettings,
        outbox: OutboxStore,
        publisher: MessagePublisher,
    ) -> OutboxDispatcher:
        return OutboxDispatcher(
            outbox=outbox,
            publisher=publisher,
            lease_duration=settings.outbox_lease_duration,
            retry_delay=settings.outbox_retry_delay,
            poll_interval=settings.outbox_poll_interval,
        )

    @provide
    def pending_manifest_processor(
        self,
        settings: CaptureSettings,
        repository: ManifestRepositoryStore,
        finalizer: CrawlFinalizer,
    ) -> PendingManifestRecover:
        return PendingManifestRecover(
            repository=repository,
            finalizer=finalizer,
            poll_interval=settings.outbox_poll_interval,
        )
