from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, cast

from domain.capture import InvalidArchiveCursor
from topology.tables import OUTBOX_TABLE

from ..codec import decode_item, encode_item
from ..records import OutboxRecord

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.type_defs import TransactWriteItemTypeDef


def with_cursor(
    request: dict[str, Any],
    cursor: dict[str, Any] | None,
) -> dict[str, Any]:
    if cursor is None:
        return request

    return {**request, "ExclusiveStartKey": cursor}


def encode_cursor(key: dict[str, Any]) -> str:
    data = json.dumps(key, sort_keys=True, separators=(",", ":")).encode()

    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def decode_cursor(cursor: str, archive_id: str) -> dict[str, Any]:
    try:
        padding = "=" * (-len(cursor) % 4)
        data = base64.urlsafe_b64decode(cursor + padding)
        key: Any = json.loads(data)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        raise InvalidArchiveCursor from error

    if not isinstance(key, dict):
        raise InvalidArchiveCursor

    typed_key = cast(dict[str, Any], key)

    try:
        decoded = decode_item(typed_key)
    except RuntimeError as error:
        raise InvalidArchiveCursor from error

    if decoded.get("archiveId") != archive_id:
        raise InvalidArchiveCursor

    if not isinstance(decoded.get("urlKey"), str):
        raise InvalidArchiveCursor

    return typed_key


def envelope_matches(
    record: OutboxRecord,
    message_type: str,
    archive_id: str,
    payload: Mapping[str, object],
) -> bool:
    return (
        record.message_type == message_type
        and record.correlation_id == archive_id
        and all(
            type(record.payload.get(key)) is type(value) and record.payload.get(key) == value
            for key, value in payload.items()
        )
    )


def outbox_put(
    message_id: str,
    correlation_id: str,
    message_type: str,
    occurred_at: float,
    payload: Mapping[str, object],
    now: float,
) -> TransactWriteItemTypeDef:
    return {
        "Put": {
            "TableName": OUTBOX_TABLE,
            "Item": {
                "messageId": {"S": message_id},
                "correlationId": {"S": correlation_id},
                "type": {"S": message_type},
                "version": {"N": "1"},
                "occurredAt": {"S": str(occurred_at)},
                "payload": {"M": encode_item(payload)},
                "status": {"S": "PENDING"},
                "attempts": {"N": "0"},
                "nextAttemptAt": {"N": str(now)},
            },
            "ConditionExpression": "attribute_not_exists(#message_id)",
            "ExpressionAttributeNames": {"#message_id": "messageId"},
        }
    }


def fence_condition(
    attempt_id: str,
    fence: int,
    now: float,
    lease_until: float | None = None,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    values: dict[str, Any] = {
        ":claimed": {"S": "CLAIMED"},
        ":attempt": {"S": attempt_id},
        ":fence": {"N": str(fence)},
    }

    if lease_until is not None:
        values[":lease"] = {"N": str(lease_until)}

    values[":now"] = {"N": str(now)}

    return (
        "#state = :claimed AND #attempt = :attempt AND #fence = :fence AND #lease > :now",
        {
            "#state": "state",
            "#attempt": "attemptId",
            "#fence": "fence",
            "#lease": "leaseUntil",
        },
        values,
    )


def reservation_condition(
    attempt_id: str,
    reservation_id: str,
    fence: int,
    now: float | None = None,
    lease_until: float | None = None,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    values: dict[str, Any] = {
        ":attempt": {"S": attempt_id},
        ":reservation": {"S": reservation_id},
        ":fence": {"N": str(fence)},
    }

    condition = "#owner = :attempt AND #reservation = :reservation AND #fence = :fence"

    if lease_until is not None:
        values[":lease"] = {"N": str(lease_until)}

    if now is not None:
        condition += " AND #lease > :now"
        values[":now"] = {"N": str(now)}

    return (
        condition,
        {
            "#owner": "ownerAttemptId",
            "#reservation": "reservationId",
            "#fence": "fence",
            "#lease": "leaseUntil",
        },
        values,
    )
