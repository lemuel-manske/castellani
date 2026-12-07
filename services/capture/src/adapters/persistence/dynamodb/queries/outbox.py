from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from contracts.envelope import Envelope
from topology.tables import OUTBOX_TABLE
from utils.types import JSON

from ..records import OutboxRecord, RecordPage, decode_outbox
from .common import with_cursor

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

_OUTBOX_INDEX = "status-nextAttemptAt-index"
_CLAIM_LIMIT = 50


def query_due_messages(
    client: DynamoDBClient,
    status: str,
    now: float,
    cursor: dict[str, Any] | None,
) -> RecordPage[OutboxRecord]:
    request: dict[str, Any] = {
        "TableName": OUTBOX_TABLE,
        "IndexName": _OUTBOX_INDEX,
        "KeyConditionExpression": "#status = :status AND #next_attempt <= :now",
        "ExpressionAttributeNames": {
            "#status": "status",
            "#next_attempt": "nextAttemptAt",
        },
        "ExpressionAttributeValues": {
            ":status": {"S": status},
            ":now": {"N": str(now)},
        },
        "Limit": _CLAIM_LIMIT,
    }

    response = client.query(**with_cursor(request, cursor))

    return RecordPage(
        items=tuple(decode_outbox(item) for item in response.get("Items", ())),
        cursor=response.get("LastEvaluatedKey"),
    )


def claim_message(
    client: DynamoDBClient,
    message_id: str,
    status: str,
    claimed_status: str,
    due_at: Decimal,
    lease_token: str,
    lease_until: float,
) -> OutboxRecord:
    response = client.update_item(
        TableName=OUTBOX_TABLE,
        Key={"messageId": {"S": message_id}},
        ConditionExpression="#status = :status AND #next_attempt = :due_at",
        UpdateExpression=(
            "SET #status = :claimed, #lease_token = :lease_token, "
            "#next_attempt = :lease_until ADD #attempts :one"
        ),
        ExpressionAttributeNames={
            "#status": "status",
            "#next_attempt": "nextAttemptAt",
            "#lease_token": "leaseToken",
            "#attempts": "attempts",
        },
        ExpressionAttributeValues={
            ":status": {"S": status},
            ":due_at": {"N": str(due_at)},
            ":claimed": {"S": claimed_status},
            ":lease_token": {"S": lease_token},
            ":lease_until": {"N": str(lease_until)},
            ":one": {"N": "1"},
        },
        ReturnValues="ALL_NEW",
    )

    return decode_outbox(response["Attributes"])


def confirm_message(
    client: DynamoDBClient,
    message_id: str,
    lease_token: str,
    claimed_status: str,
    published_status: str,
    published_at: str,
    now: float,
) -> None:
    client.update_item(
        TableName=OUTBOX_TABLE,
        Key={"messageId": {"S": message_id}},
        ConditionExpression=(
            "#status = :claimed AND #lease_token = :lease_token AND #next_attempt > :lease_now"
        ),
        UpdateExpression=("SET #status = :published, #published_at = :now REMOVE #lease_token"),
        ExpressionAttributeNames={
            "#status": "status",
            "#lease_token": "leaseToken",
            "#published_at": "publishedAt",
            "#next_attempt": "nextAttemptAt",
        },
        ExpressionAttributeValues={
            ":claimed": {"S": claimed_status},
            ":lease_token": {"S": lease_token},
            ":published": {"S": published_status},
            ":now": {"S": published_at},
            ":lease_now": {"N": str(now)},
        },
    )


def reschedule_message(
    client: DynamoDBClient,
    message_id: str,
    lease_token: str,
    claimed_status: str,
    pending_status: str,
    next_attempt_at: float,
    now: float,
) -> None:
    client.update_item(
        TableName=OUTBOX_TABLE,
        Key={"messageId": {"S": message_id}},
        ConditionExpression=(
            "#status = :claimed AND #lease_token = :lease_token AND #next_attempt > :now"
        ),
        UpdateExpression=(
            "SET #status = :pending, #next_attempt = :next_attempt REMOVE #lease_token"
        ),
        ExpressionAttributeNames={
            "#status": "status",
            "#lease_token": "leaseToken",
            "#next_attempt": "nextAttemptAt",
        },
        ExpressionAttributeValues={
            ":claimed": {"S": claimed_status},
            ":lease_token": {"S": lease_token},
            ":pending": {"S": pending_status},
            ":next_attempt": {"N": str(next_attempt_at)},
            ":now": {"N": str(now)},
        },
    )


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
