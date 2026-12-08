from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Entity
from .frontier import ArchiveRunID

DEAD_LETTER_PENDING = "PENDING"
DEAD_LETTER_RECONCILED = "RECONCILED"

REASON_INVALID_MESSAGE = "INVALID_MESSAGE"
REASON_RETRIES_EXHAUSTED = "RETRIES_EXHAUSTED"
REASON_UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
REASON_INVALID_DECISION = "INVALID_DECISION"


@dataclass(frozen=True)
class DeadLetter(Entity):
    message_id: str

    message_type: str
    reason_code: str
    correlation_id: str | None = None
    resource_id: str | None = None

    archive_run_id: ArchiveRunID | None = None

    status: str = DEAD_LETTER_PENDING


class DeadLetterStore(ABC):
    @abstractmethod
    async def record(self, letter: DeadLetter) -> None: ...

    @abstractmethod
    async def find(self, message_id: str) -> DeadLetter | None: ...

    @abstractmethod
    async def resolve(self, message_id: str) -> None: ...
