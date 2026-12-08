from typing import Any

from domain.capture.dead_letter import DEAD_LETTER_PENDING, DeadLetter

from ..records import DeadLetterRecord


def dead_letter_from_record(record: DeadLetterRecord) -> DeadLetter:
    return DeadLetter(
        message_id=record.message_id,
        message_type=record.message_type,
        reason_code=record.reason_code,
        correlation_id=record.correlation_id,
        archive_run_id=record.archive_id,
        resource_id=record.resource_id,
        status=record.status,
    )


def dead_letter_item(letter: DeadLetter, recorded_at: float) -> dict[str, Any]:
    item: dict[str, Any] = {
        "messageId": {"S": letter.message_id},
        "type": {"S": letter.message_type},
        "reasonCode": {"S": letter.reason_code},
        "recordedAt": {"N": str(recorded_at)},
        "status": {"S": DEAD_LETTER_PENDING},
    }

    for key, value in (
        ("correlationId", letter.correlation_id),
        ("archiveId", letter.archive_run_id),
        ("resourceId", letter.resource_id),
    ):
        if value is not None:
            item[key] = {"S": value}

    return item
