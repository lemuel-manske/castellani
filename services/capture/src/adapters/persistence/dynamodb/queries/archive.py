from __future__ import annotations

import base64
import binascii
import json
from typing import TYPE_CHECKING, Any, cast

from domain.capture import (
    TASK_CLAIMED,
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_PENDING,
    TASK_WAITING_FOR_AUTH,
    ArchivePage,
    AuthWait,
    AuthWaitPage,
    InvalidArchiveCursor,
    PageListing,
    SnapshotReference,
)
from topology.tables import FRONTIER_TABLE, SNAPSHOTS_TABLE

from ..values import number_from_item, optional_string, optional_string_list, string_from_item
from .common import with_cursor
from .task import query_waiting_tasks, read_run

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

PAGE_STATUSES = {
    TASK_PENDING: "PENDING",
    TASK_CLAIMED: "RUNNING",
    TASK_WAITING_FOR_AUTH: "WAITING_FOR_AUTH",
    TASK_COMPLETED: "CAPTURED",
    TASK_FAILED: "FAILED",
}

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
    items = tuple(page_from_item(item) for item in rows[:limit])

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


def read_auth_wait(client: DynamoDBClient, archive_id: str) -> AuthWait | None:
    run = read_run(client, archive_id)

    if run is None:
        return None

    waiting = query_waiting_tasks(client, archive_id)

    if not waiting:
        return None

    return AuthWait(
        archive_id=archive_id,
        seed_url=string_from_item(run, "seedUrl"),
        auth_generation=int(number_from_item(run, "authGeneration", default=0)),
        pages=tuple(AuthWaitPage(url=page[4], reason_code=page[5]) for page in waiting),
    )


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

    if item is None or string_from_item(item, "archiveId") != archive_id:
        return None

    return SnapshotReference(
        archive_id=archive_id,
        snapshot_id=snapshot_id,
        url=string_from_item(item, "url"),
        final_url=optional_string(item, "finalUrl") or "",
        captured_at=string_from_item(item, "capturedAt"),
        content_type=optional_string(item, "contentType") or None,
    )


def page_from_item(item: dict[str, Any]) -> ArchivePage:
    state = string_from_item(item, "state")

    try:
        status = PAGE_STATUSES[state]
    except KeyError as error:
        raise RuntimeError(f"unknown page state: {state}") from error

    return ArchivePage(
        url=string_from_item(item, "url"),
        status=status,
        snapshot_id=optional_string(item, "snapshotId") or None,
        error_code=optional_string(item, "failureReason") or None,
        captured_at=optional_string(item, "capturedAt") or None,
        min_depth=int(number_from_item(item, "depth", default=0)),
        outcome_code=optional_string(item, "outcomeCode"),
        missing_resources=optional_string_list(item, "missingResources"),
    )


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

    if optional_string(typed_key, "archiveId") != archive_id:
        raise InvalidArchiveCursor

    if not isinstance(optional_string(typed_key, "urlKey"), str):
        raise InvalidArchiveCursor

    return typed_key
