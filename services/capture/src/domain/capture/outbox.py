from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Databag

OUTBOX_PENDING = "PENDING"
OUTBOX_CLAIMED = "CLAIMED"
OUTBOX_PUBLISHED = "PUBLISHED"


class OutboxLeaseLostError(RuntimeError):
    """Raised when an outbox message is no longer owned by this dispatcher."""


@dataclass(frozen=True)
class OutboxMessage(Databag):
    """A durable message claimed for publication."""

    message_id: str
    message_type: str
    envelope: bytes
    lease_token: str


class OutboxStore(ABC):
    @abstractmethod
    async def claim(self, lease_duration: float) -> OutboxMessage | None: ...

    @abstractmethod
    async def confirm(self, message: OutboxMessage) -> None: ...

    @abstractmethod
    async def reschedule(self, message: OutboxMessage, delay: float) -> None: ...
