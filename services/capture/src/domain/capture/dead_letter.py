from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Final

from ..roles import Entity
from .archive import ArchiveID

DEAD_LETTER_PENDING: Final = "PENDING"
DEAD_LETTER_RECONCILED: Final = "RECONCILED"

REASON_INVALID_MESSAGE: Final = "INVALID_MESSAGE"
REASON_RETRIES_EXHAUSTED: Final = "RETRIES_EXHAUSTED"
REASON_UNSUPPORTED_VERSION: Final = "UNSUPPORTED_VERSION"
REASON_INVALID_DECISION: Final = "INVALID_DECISION"


@dataclass(frozen=True)
class DeadLetter(Entity):
    message_id: str

    message_type: str
    reason_code: str
    correlation_id: str | None = None
    resource_id: str | None = None

    archive_id: ArchiveID | None = None

    status: str = DEAD_LETTER_PENDING


class DeadLetterStore(ABC):
    @abstractmethod
    async def record(self, letter: DeadLetter) -> None: ...

    @abstractmethod
    async def find(self, message_id: str) -> DeadLetter | None: ...

    @abstractmethod
    async def resolve(self, message_id: str) -> None: ...
