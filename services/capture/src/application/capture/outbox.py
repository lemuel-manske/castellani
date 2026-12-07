import asyncio

from application.capture.ports.messaging import MessagePublisher
from domain.capture.outbox import OutboxStore

DEFAULT_LEASE_DURATION = 30.0
DEFAULT_RETRY_DELAY = 5.0
DEFAULT_POLL_INTERVAL = 0.5


class OutboxDispatcher:
    """Delivers durable outbox messages and records their publication outcome."""

    def __init__(
        self,
        outbox: OutboxStore,
        publisher: MessagePublisher,
        lease_duration: float = DEFAULT_LEASE_DURATION,
        retry_delay: float = DEFAULT_RETRY_DELAY,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
    ) -> None:
        self.outbox = outbox
        self.publisher = publisher

        self.lease_duration = lease_duration
        self.retry_delay = retry_delay
        self.poll_interval = poll_interval

    async def run(self) -> None:
        while True:
            try:
                dispatched = await self._dispatch_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                dispatched = False

            if not dispatched:
                await asyncio.sleep(self.poll_interval)

    async def _dispatch_once(self) -> bool:
        message = await self.outbox.claim(self.lease_duration)

        if message is None:
            return False

        try:
            await self.publisher.publish(
                message.message_id,
                message.message_type,
                message.envelope,
            )
        except Exception:
            await self.outbox.reschedule(message, self.retry_delay)

            return True

        await self.outbox.confirm(message)

        return True
