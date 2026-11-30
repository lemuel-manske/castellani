from dataclasses import dataclass

DEAD_LETTER_PENDING = "PENDING"
DEAD_LETTER_RECONCILED = "RECONCILED"

REASON_INVALID_MESSAGE = "INVALID_MESSAGE"
REASON_RETRIES_EXHAUSTED = "RETRIES_EXHAUSTED"
REASON_UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
REASON_INVALID_DECISION = "INVALID_DECISION"


@dataclass(frozen=True)
class DeadLetter:
    message_id: str
    message_type: str
    reason_code: str
    correlation_id: str | None = None
    archive_id: str | None = None
    resource_id: str | None = None
    status: str = DEAD_LETTER_PENDING
