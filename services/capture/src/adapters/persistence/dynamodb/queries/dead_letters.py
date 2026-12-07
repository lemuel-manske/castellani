from __future__ import annotations

from typing import TYPE_CHECKING

from domain.capture.dead_letter import (
    DEAD_LETTER_PENDING,
    DEAD_LETTER_RECONCILED,
    DeadLetter,
)
from topology.tables import DEAD_LETTERS_TABLE

from ..mappers.dead_letter import dead_letter_from_record, dead_letter_item
from ..records import decode_dead_letter

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


def record_dead_letter(
    client: DynamoDBClient,
    letter: DeadLetter,
    recorded_at: float,
) -> None:
    client.put_item(
        TableName=DEAD_LETTERS_TABLE,
        Item=dead_letter_item(letter, recorded_at),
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

    return dead_letter_from_record(record)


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
