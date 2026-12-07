from __future__ import annotations

from typing import TYPE_CHECKING, Any

from domain.capture import (
    PageListing,
    SnapshotReference,
)
from topology.tables import FRONTIER_TABLE, SNAPSHOTS_TABLE

from ..mappers.archive import page_from_record, snapshot_reference_from_record
from ..records import decode_frontier, decode_snapshot
from .common import with_cursor, decode_cursor, encode_cursor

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
