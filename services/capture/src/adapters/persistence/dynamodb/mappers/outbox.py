from contracts.envelope import Envelope
from utils.types import JSON

from ..records import OutboxRecord


def message_from_record(record: OutboxRecord) -> Envelope[JSON]:
    if record.version != 1:
        raise RuntimeError("DynamoDB outbox record has an unsupported envelope version")

    return {
        "messageId": record.message_id,
        "correlationId": record.correlation_id,
        "type": record.message_type,
        "version": 1,
        "occurredAt": record.occurred_at,
        "payload": record.payload,
    }
