from __future__ import annotations

from typing import TYPE_CHECKING, Any

from domain.capture.dead_letter import (
    DEAD_LETTER_PENDING,
    DEAD_LETTER_RECONCILED,
    DeadLetter,
)
from topology.tables import DEAD_LETTERS_TABLE

from ..records import decode_dead_letter

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


def record_dead_letter(
    client: DynamoDBClient,
    letter: DeadLetter,
    recorded_at: float,
) -> None:
    item: dict[str, Any] = {
        "messageId": {"S": letter.message_id},
        "type": {"S": letter.message_type},
        "reasonCode": {"S": letter.reason_code},
        "recordedAt": {"N": str(recorded_at)},
        "status": {"S": DEAD_LETTER_PENDING},
    }

    for key, value in (
        ("correlationId", letter.correlation_id),
        ("archiveId", letter.archive_id),
        ("resourceId", letter.resource_id),
    ):
        if value is not None:
            item[key] = {"S": value}

    client.put_item(
        TableName=DEAD_LETTERS_TABLE,
        Item=item,
        ConditionExpression="attribute_not_exists(#message_id)",
        ExpressionAttributeNames={"#message_id": "messageId"},
    )


def find_dead_letter(
    client: DynamoDBClient,
    message_id: str,
) -> DeadLetter | None:
    response = client.get_item(
        TableName=DEAD_LETTERS_TABLE,
        Key={"messageId": {"S": message_id}},
        ConsistentRead=True,
    )

    stored = response.get("Item")

    if stored is None:
        return None

    record = decode_dead_letter(stored)

    return DeadLetter(
        message_id=record.message_id,
        message_type=record.message_type,
        reason_code=record.reason_code,
        correlation_id=record.correlation_id,
        archive_id=record.archive_id,
        resource_id=record.resource_id,
        status=record.status,
    )


def resolve_dead_letter(
    client: DynamoDBClient,
    message_id: str,
    reconciled_at: float,
) -> None:
    client.update_item(
        TableName=DEAD_LETTERS_TABLE,
        Key={"messageId": {"S": message_id}},
        UpdateExpression="SET #status = :status, #reconciled = :reconciled",
        ConditionExpression="#status = :pending",
        ExpressionAttributeNames={
            "#status": "status",
            "#reconciled": "reconciledAt",
        },
        ExpressionAttributeValues={
            ":status": {"S": DEAD_LETTER_RECONCILED},
            ":pending": {"S": DEAD_LETTER_PENDING},
            ":reconciled": {"N": str(reconciled_at)},
        },
    )
