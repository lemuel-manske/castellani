from __future__ import annotations

import base64
import binascii
import json
from typing import TYPE_CHECKING, Any, cast

from domain.capture import (
    InvalidArchiveCursor,
    PageListing,
    SnapshotReference,
)
from topology.tables import FRONTIER_TABLE, SNAPSHOTS_TABLE

from ..codec import decode_item
from ..mappers.archive import page_from_record, snapshot_reference_from_record
from ..records import decode_frontier, decode_snapshot
from .common import with_cursor

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

MAX_PAGE_LIMIT = 100


def query_pages(
    client: DynamoDBClient,
    archive_id: str,
    limit: int,
    cursor: str | None,
) -> PageListing:
    request: dict[str, Any] = {
        "TableName": FRONTIER_TABLE,
        "KeyConditionExpression": "archiveId = :archive_id",
        "ExpressionAttributeValues": {":archive_id": {"S": archive_id}},
        "Limit": limit + 1,
    }

    start_key = decode_cursor(cursor, archive_id) if cursor is not None else None

    response = client.query(**with_cursor(request, start_key))

    rows = tuple(response.get("Items", ()))
    items = tuple(page_from_record(decode_frontier(item)) for item in rows[:limit])

    next_cursor = None

    if len(rows) > limit:
        last_item = rows[limit - 1]
        next_cursor = encode_cursor(
            {
                "archiveId": last_item["archiveId"],
                "urlKey": last_item["urlKey"],
            }
        )

    return PageListing(items=items, next_cursor=next_cursor)


def read_snapshot(
    client: DynamoDBClient,
    archive_id: str,
    snapshot_id: str,
) -> SnapshotReference | None:
    response = client.get_item(
        TableName=SNAPSHOTS_TABLE,
        Key={"snapshotId": {"S": snapshot_id}},
        ConsistentRead=True,
    )

    item = response.get("Item")

    if item is None:
        return None

    record = decode_snapshot(item)

    if record.archive_id != archive_id:
        return None

    return snapshot_reference_from_record(record)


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
