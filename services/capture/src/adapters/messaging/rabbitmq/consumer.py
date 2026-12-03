import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from hashlib import sha256
from typing import cast

import aio_pika
from aio_pika.abc import (
    AbstractChannel,
    AbstractIncomingMessage,
    AbstractQueue,
    AbstractRobustConnection,
)

from application.capture.dead_letters import DeadLetterAccounting
from contracts.envelope import Envelope
from contracts.messages import (
    ARCHIVE_COMPENSATION_DECIDED_EVENT,
    ARCHIVE_PUBLICATION_DECIDED_EVENT,
    CAPTURE_PAGE_EVENT,
    START_CRAWL_EVENT,
    ArchiveCompensationDecidedEnvelope,
    ArchivePublicationDecidedEnvelope,
    CapturePagePayload,
    StartCrawlPayload,
)
from contracts.validation import validate_message
from domain.capture import (
    REASON_INVALID_MESSAGE,
    DeadLetter,
)
from ports.messaging import (
    ArchiveCompensationConsumer,
    ArchiveCompensationMessage,
    ArchivePublicationConsumer,
    ArchivePublicationMessage,
    PageTaskConsumer,
    PageTaskMessage,
    StartCrawlConsumer,
    StartCrawlMessage,
)
from topology.messaging import (
    CAPTURE_COMPENSATION_QUEUE,
    CAPTURE_COMPENSATION_RETRY_QUEUE,
    CAPTURE_DEAD_EXCHANGE,
    CAPTURE_PAGE_QUEUE,
    CAPTURE_PAGE_RETRY_QUEUE,
    CAPTURE_PUBLICATION_QUEUE,
    CAPTURE_PUBLICATION_RETRY_QUEUE,
    MAX_DELIVERY_RETRIES,
    START_CRAWL_QUEUE,
    START_CRAWL_RETRY_QUEUE,
)
from utils.types import JSON


@dataclass(frozen=True)
class ValidatedDelivery:
    message: AbstractIncomingMessage
    channel: AbstractChannel
    envelope: Envelope[JSON]
    retry_exhausted: bool


class RabbitMQValidatedConsumer:
    """Abstract consumer that consumes validated envelopes from the provisioned queue."""

    def __init__(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
        event: str,
        queue_name: str,
        retry_queue: str,
    ) -> None:
        self.connection = connection
        self.queue_name = queue_name
        self.event = event
        self.retry_queue = retry_queue
        self.accounting = accounting

        self._stopping = asyncio.Event()
        self._deliveries: asyncio.Queue[ValidatedDelivery | None] | None = None

    async def deliveries(
        self,
        ready: asyncio.Event | None = None,
    ) -> AsyncGenerator[ValidatedDelivery]:
        channel = await self.connection.channel()

        deliveries: asyncio.Queue[ValidatedDelivery | None] = asyncio.Queue()

        if self._stopping.is_set():
            deliveries.put_nowait(None)

        self._deliveries = deliveries

        queue: AbstractQueue | None = None

        consumer_tag: str | None = None

        async def consume(message: AbstractIncomingMessage) -> None:
            envelope = validate_message(message.body, self.event)

            if envelope is None:
                letter = dead_letter_from_invalid_message(message)

                try:
                    await self.accounting.account(letter)
                    await publish_dead_letter(channel, message)
                    await message.ack()
                except Exception:
                    await message.reject(requeue=True)

                return

            await deliveries.put(
                ValidatedDelivery(
                    message=message,
                    channel=channel,
                    envelope=envelope,
                    retry_exhausted=retry_count(message, self.retry_queue) >= MAX_DELIVERY_RETRIES,
                )
            )

        try:
            await channel.set_qos(prefetch_count=1)

            queue = await channel.get_queue(self.queue_name)

            consumer_tag = await queue.consume(consume)

            if ready is not None:
                ready.set()

            while (delivery := await deliveries.get()) is not None:
                yield delivery
        finally:
            self._deliveries = None

            try:
                if queue is not None and consumer_tag is not None:
                    await queue.cancel(consumer_tag)
            finally:
                await channel.close()

    def stop(self) -> None:
        self._stopping.set()

        if self._deliveries is not None:
            self._deliveries.put_nowait(None)


class RabbitMQPageTaskMessage(PageTaskMessage):
    """A validated CapturePage delivery exposed through a broker-agnostic API."""

    def __init__(
        self,
        message: AbstractIncomingMessage,
        channel: AbstractChannel,
        envelope: Envelope[CapturePagePayload],
        accounting: DeadLetterAccounting,
        retry_exhausted: bool,
    ) -> None:
        payload = envelope["payload"]

        self._message = message
        self._channel = channel
        self._accounting = accounting

        self.archive_id = payload["archiveId"]
        self.url_key = payload["urlKey"]
        self.message_id = envelope["messageId"]
        self.message_type = envelope["type"]
        self.correlation_id = envelope["correlationId"]
        self.retry_exhausted = retry_exhausted

    async def ack(self) -> None:
        await self._message.ack()

    async def reject(self) -> None:
        await self._message.reject(requeue=False)

    async def dead_letter(self, reason_code: str) -> None:
        letter = DeadLetter(
            message_id=self.message_id,
            message_type=self.message_type,
            reason_code=reason_code,
            correlation_id=self.correlation_id,
            archive_id=self.archive_id,
            resource_id=self.url_key,
        )

        try:
            await self._accounting.account(letter)
            await publish_dead_letter(self._channel, self._message)
            await self._message.ack()
        except Exception:
            await self._message.reject(requeue=True)


class RabbitMQPageTaskConsumer(PageTaskConsumer):
    """Consumes validated CapturePage envelopes from the provisioned queue."""

    def __init__(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> None:
        self.source = RabbitMQValidatedConsumer(
            connection=connection,
            queue_name=CAPTURE_PAGE_QUEUE,
            event=CAPTURE_PAGE_EVENT,
            retry_queue=CAPTURE_PAGE_RETRY_QUEUE,
            accounting=accounting,
        )

    async def messages(
        self,
        ready: asyncio.Event | None = None,
    ) -> AsyncGenerator[RabbitMQPageTaskMessage]:
        async for delivery in self.source.deliveries(ready=ready):
            yield RabbitMQPageTaskMessage(
                message=delivery.message,
                channel=delivery.channel,
                envelope=cast(Envelope[CapturePagePayload], delivery.envelope),
                accounting=self.source.accounting,
                retry_exhausted=delivery.retry_exhausted,
            )

    def stop(self) -> None:
        self.source.stop()


class RabbitMQStartCrawlMessage(StartCrawlMessage):
    """A validated StartCrawl delivery exposed through a broker-agnostic API."""

    def __init__(
        self,
        message: AbstractIncomingMessage,
        channel: AbstractChannel,
        envelope: Envelope[StartCrawlPayload],
        accounting: DeadLetterAccounting,
        retry_exhausted: bool,
    ) -> None:
        payload = envelope["payload"]

        self._message = message
        self._channel = channel
        self._accounting = accounting

        self.archive_id = payload["archiveId"]
        self.seed_url = payload["seedUrl"]
        self.max_depth = payload["maxDepth"]
        self.max_pages = payload["maxPages"]
        self.collection_id = payload.get("collectionId")
        self.allowed_origins = tuple(payload.get("allowedOrigins", []))
        self.auth_generation = payload.get("authGeneration")
        self.auth_import_id = payload.get("authImportId")
        self.normalizer_version = payload.get("normalizerVersion")
        self.message_id = envelope["messageId"]
        self.message_type = envelope["type"]
        self.correlation_id = envelope["correlationId"]

        self.retry_exhausted = retry_exhausted

    async def ack(self) -> None:
        await self._message.ack()

    async def reject(self) -> None:
        await self._message.reject(requeue=False)

    async def dead_letter(self, reason_code: str) -> None:
        letter = DeadLetter(
            message_id=self.message_id,
            message_type=self.message_type,
            reason_code=reason_code,
            correlation_id=self.correlation_id,
            archive_id=self.archive_id,
        )

        try:
            await self._accounting.account(letter)
            await publish_dead_letter(self._channel, self._message)
            await self._message.ack()
        except Exception:
            await self._message.reject(requeue=True)


class RabbitMQStartCrawlConsumer(StartCrawlConsumer):
    """Consumes validated StartCrawl envelopes from the provisioned queue."""

    def __init__(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> None:
        self.source = RabbitMQValidatedConsumer(
            connection=connection,
            queue_name=START_CRAWL_QUEUE,
            event=START_CRAWL_EVENT,
            retry_queue=START_CRAWL_RETRY_QUEUE,
            accounting=accounting,
        )

    async def messages(
        self,
        ready: asyncio.Event | None = None,
    ) -> AsyncGenerator[RabbitMQStartCrawlMessage]:
        async for delivery in self.source.deliveries(ready=ready):
            yield RabbitMQStartCrawlMessage(
                message=delivery.message,
                channel=delivery.channel,
                envelope=cast(Envelope[StartCrawlPayload], delivery.envelope),
                accounting=self.source.accounting,
                retry_exhausted=delivery.retry_exhausted,
            )

    def stop(self) -> None:
        self.source.stop()


class RabbitMQPublicationDecisionMessage(ArchivePublicationMessage):
    """A validated ArchivePublicationDecided delivery."""

    def __init__(
        self,
        message: AbstractIncomingMessage,
        channel: AbstractChannel,
        envelope: ArchivePublicationDecidedEnvelope,
        accounting: DeadLetterAccounting,
        retry_exhausted: bool,
    ) -> None:
        payload = envelope["payload"]

        self._message = message
        self._channel = channel
        self._accounting = accounting

        self.archive_id = payload["archiveId"]
        self.correlation_id = envelope["correlationId"]
        self.decision_version = payload["decisionVersion"]
        self.package_digest = payload["packageDigest"]
        self.occurred_at = envelope["occurredAt"]
        self.message_id = envelope["messageId"]
        self.message_type = envelope["type"]
        self.retry_exhausted = retry_exhausted

    async def ack(self) -> None:
        await self._message.ack()

    async def reject(self) -> None:
        await self._message.reject(requeue=False)

    async def dead_letter(self, reason_code: str) -> None:
        letter = DeadLetter(
            message_id=self.message_id,
            message_type=self.message_type,
            reason_code=reason_code,
            correlation_id=self.correlation_id,
            archive_id=self.archive_id,
        )

        try:
            await self._accounting.account(letter)
            await publish_dead_letter(self._channel, self._message)
            await self._message.ack()
        except Exception:
            await self._message.reject(requeue=True)


class RabbitMQPublicationDecisionConsumer(ArchivePublicationConsumer):
    """Consumes validated publication decisions from Capture's private queue."""

    def __init__(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> None:
        self.source = RabbitMQValidatedConsumer(
            connection=connection,
            queue_name=CAPTURE_PUBLICATION_QUEUE,
            event=ARCHIVE_PUBLICATION_DECIDED_EVENT,
            retry_queue=CAPTURE_PUBLICATION_RETRY_QUEUE,
            accounting=accounting,
        )

    async def messages(
        self,
        ready: asyncio.Event | None = None,
    ) -> AsyncGenerator[RabbitMQPublicationDecisionMessage]:
        async for delivery in self.source.deliveries(ready=ready):
            yield RabbitMQPublicationDecisionMessage(
                message=delivery.message,
                channel=delivery.channel,
                envelope=cast(ArchivePublicationDecidedEnvelope, delivery.envelope),
                accounting=self.source.accounting,
                retry_exhausted=delivery.retry_exhausted,
            )

    def stop(self) -> None:
        self.source.stop()


class RabbitMQCompensationDecisionMessage(ArchiveCompensationMessage):
    """A validated ArchiveCompensationDecided delivery."""

    def __init__(
        self,
        message: AbstractIncomingMessage,
        channel: AbstractChannel,
        envelope: ArchiveCompensationDecidedEnvelope,
        accounting: DeadLetterAccounting,
        retry_exhausted: bool,
    ) -> None:
        payload = envelope["payload"]

        self._message = message
        self._channel = channel
        self._accounting = accounting

        self.archive_id = payload["archiveId"]
        self.correlation_id = envelope["correlationId"]
        self.decision_version = payload["decisionVersion"]
        self.reason_code = payload["reasonCode"]
        self.occurred_at = envelope["occurredAt"]
        self.message_id = envelope["messageId"]
        self.message_type = envelope["type"]
        self.retry_exhausted = retry_exhausted

    async def ack(self) -> None:
        await self._message.ack()

    async def reject(self) -> None:
        await self._message.reject(requeue=False)

    async def dead_letter(self, reason_code: str) -> None:
        letter = DeadLetter(
            message_id=self.message_id,
            message_type=self.message_type,
            reason_code=reason_code,
            correlation_id=self.correlation_id,
            archive_id=self.archive_id,
        )

        try:
            await self._accounting.account(letter)
            await publish_dead_letter(self._channel, self._message)
            await self._message.ack()
        except Exception:
            await self._message.reject(requeue=True)


class RabbitMQCompensationDecisionConsumer(ArchiveCompensationConsumer):
    """Consumes validated compensation decisions from Capture's private queue."""

    def __init__(
        self,
        connection: AbstractRobustConnection,
        accounting: DeadLetterAccounting,
    ) -> None:
        self.source = RabbitMQValidatedConsumer(
            connection=connection,
            queue_name=CAPTURE_COMPENSATION_QUEUE,
            event=ARCHIVE_COMPENSATION_DECIDED_EVENT,
            retry_queue=CAPTURE_COMPENSATION_RETRY_QUEUE,
            accounting=accounting,
        )

    async def messages(
        self,
        ready: asyncio.Event | None = None,
    ) -> AsyncGenerator[RabbitMQCompensationDecisionMessage]:
        async for delivery in self.source.deliveries(ready=ready):
            yield RabbitMQCompensationDecisionMessage(
                message=delivery.message,
                channel=delivery.channel,
                envelope=cast(ArchiveCompensationDecidedEnvelope, delivery.envelope),
                accounting=self.source.accounting,
                retry_exhausted=delivery.retry_exhausted,
            )

    def stop(self) -> None:
        self.source.stop()


def dead_letter_from_invalid_message(message: AbstractIncomingMessage) -> DeadLetter:
    info = message.info()
    message_id = info.get("message_id")

    if not isinstance(message_id, str) or not message_id:
        message_id = sha256(message.body).hexdigest()

    message_type = info.get("type")
    correlation_id = info.get("correlation_id")

    return DeadLetter(
        message_id=message_id,
        message_type=message_type if isinstance(message_type, str) else "UNKNOWN",
        reason_code=REASON_INVALID_MESSAGE,
        correlation_id=correlation_id if isinstance(correlation_id, str) else None,
    )


def retry_count(
    message: AbstractIncomingMessage,
    retry_queue: str = CAPTURE_PAGE_RETRY_QUEUE,
) -> int:
    headers = message.info().get("headers")

    if not isinstance(headers, dict):
        return 0

    deaths = headers.get("x-death")

    if not isinstance(deaths, list | tuple):
        return 0

    count = 0

    for death in deaths:
        if not isinstance(death, dict):
            continue

        if death.get("queue") != retry_queue:
            continue

        attempts = death.get("count")

        if isinstance(attempts, int) and not isinstance(attempts, bool):
            count += attempts

    return count


async def publish_dead_letter(
    channel: AbstractChannel,
    message: AbstractIncomingMessage,
) -> None:
    info = message.info()
    exchange = await channel.get_exchange(CAPTURE_DEAD_EXCHANGE)

    await exchange.publish(
        aio_pika.Message(
            body=message.body,
            headers=info.get("headers"),
            content_type=info.get("content_type"),
            delivery_mode=info.get("delivery_mode"),
            correlation_id=info.get("correlation_id"),
            message_id=info.get("message_id"),
            type=info.get("type"),
        ),
        routing_key="",
    )
