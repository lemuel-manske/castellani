from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from domain.capture import DEAD_LETTER_PENDING, DEAD_LETTER_RECONCILED, DeadLetter
from topology.tables import DEAD_LETTERS_TABLE

from ..values import optional_string, string_from_item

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

    item = cast(dict[str, Any], stored)

    return DeadLetter(
        message_id=string_from_item(item, "messageId"),
        message_type=string_from_item(item, "type"),
        reason_code=string_from_item(item, "reasonCode"),
        correlation_id=optional_string(item, "correlationId"),
        archive_id=optional_string(item, "archiveId"),
        resource_id=optional_string(item, "resourceId"),
        status=string_from_item(item, "status"),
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
