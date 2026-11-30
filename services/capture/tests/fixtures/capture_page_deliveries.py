import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import cast

import aio_pika
import pytest
from aio_pika.abc import AbstractChannel, AbstractQueue, AbstractRobustConnection

from adapters.messaging.rabbitmq.consumer import RabbitMQPageTaskMessage, retry_count
from application.capture.dead_letters import DeadLetterAccounting
from contracts.envelope import Envelope
from contracts.messages import CAPTURE_PAGE_EVENT, CapturePagePayload
from topology.messaging import (
    CAPTURE_DEAD_QUEUE,
    CAPTURE_EXCHANGE_NAME,
    CAPTURE_PAGE_QUEUE,
    CAPTURE_PAGE_RETRY_QUEUE,
    MAX_DELIVERY_RETRIES,
)


@dataclass(frozen=True)
class PageTaskQueueSnapshot:
    page_messages: list[Envelope[CapturePagePayload]]
    dead_letters: list[Envelope[CapturePagePayload]]


class CapturePageDeliveries:
    def __init__(
        self,
        channel: AbstractChannel,
        page_queue: AbstractQueue,
        dead_queue: AbstractQueue,
    ) -> None:
        self._channel = channel
        self._page_queue = page_queue
        self._dead_queue = dead_queue

    async def deliver(
        self,
        envelope: Envelope[CapturePagePayload],
        accounting: DeadLetterAccounting,
    ) -> RabbitMQPageTaskMessage:
        exchange = await self._channel.get_exchange(CAPTURE_EXCHANGE_NAME)

        await exchange.publish(
            aio_pika.Message(
                body=json.dumps(envelope).encode(),
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                headers={
                    "x-death": [
                        {
                            "queue": CAPTURE_PAGE_RETRY_QUEUE,
                            "count": MAX_DELIVERY_RETRIES,
                        }
                    ]
                },
                correlation_id=envelope["correlationId"],
                message_id=envelope["messageId"],
                type=envelope["type"],
            ),
            routing_key=CAPTURE_PAGE_EVENT,
        )

        message = await self._page_queue.get(timeout=5)

        return RabbitMQPageTaskMessage(
            message=message,
            channel=self._channel,
            envelope=envelope,
            accounting=accounting,
            retry_exhausted=retry_count(message, CAPTURE_PAGE_RETRY_QUEUE) >= MAX_DELIVERY_RETRIES,
        )

    async def snapshot(self) -> PageTaskQueueSnapshot:
        return PageTaskQueueSnapshot(
            page_messages=await self._drain(self._page_queue),
            dead_letters=await self._drain(self._dead_queue),
        )

    async def _drain(self, queue: AbstractQueue) -> list[Envelope[CapturePagePayload]]:
        envelopes: list[Envelope[CapturePagePayload]] = []

        while (message := await queue.get(timeout=0.2, fail=False)) is not None:
            envelopes.append(cast(Envelope[CapturePagePayload], json.loads(message.body)))

            await message.ack()

        return envelopes


@pytest.fixture
async def page_tasks(
    rabbitmq: AbstractRobustConnection,
) -> AsyncIterator[CapturePageDeliveries]:
    channel = await rabbitmq.channel()

    page_queue = await channel.get_queue(CAPTURE_PAGE_QUEUE)
    dead_queue = await channel.get_queue(CAPTURE_DEAD_QUEUE)

    await purge(page_queue, dead_queue)

    try:
        yield CapturePageDeliveries(channel, page_queue, dead_queue)
    finally:
        await channel.close()

        cleanup = await rabbitmq.channel()

        cleanup_page = await cleanup.get_queue(CAPTURE_PAGE_QUEUE)
        cleanup_dead = await cleanup.get_queue(CAPTURE_DEAD_QUEUE)

        await purge(cleanup_page, cleanup_dead)
        await cleanup.close()


async def purge(*queues: AbstractQueue) -> None:
    for queue in queues:
        await queue.purge()
