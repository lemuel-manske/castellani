from collections.abc import AsyncIterator

import aio_pika
from aio_pika.abc import AbstractRobustConnection
from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from adapters.messaging.rabbitmq.consumer import (
    RabbitMQCompensationDecisionConsumer,
    RabbitMQPageTaskConsumer,
    RabbitMQPublicationDecisionConsumer,
    RabbitMQStartCrawlConsumer,
)
from adapters.messaging.rabbitmq.publisher import RabbitMQMessagePublisher
from application.capture.dead_letters import DeadLetterAccounting
from application.capture.ports.messaging import (
    ArchiveCompensationConsumer,
    ArchivePublicationConsumer,
    MessagePublisher,
    PageTaskConsumer,
    StartCrawlConsumer,
)
from capture.settings import CaptureSettings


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


class PersistenceProvider(Provider):
    scope = Scope.APP
