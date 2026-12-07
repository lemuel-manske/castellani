from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from contracts.messages import CAPTURE_PAGE_EVENT, CapturePagePayload
from domain.capture import TASK_PENDING, URL, Crawl
from topology.tables import FRONTIER_TABLE, RUNS_TABLE

from ..mappers.crawl import started_crawl_item
from .common import outbox_put

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import TransactWriteItemTypeDef


def seed_run_transaction(
    client: DynamoDBClient,
    crawl: Crawl,
    message_id: str,
    now: float,
) -> None:
    identity = URL.of(crawl.seed_url)
    occurred_at = datetime.fromtimestamp(now, UTC).isoformat().replace("+00:00", "Z")

    run_item = started_crawl_item(crawl.start(occurred_at))

    payload: CapturePagePayload = {
        "archiveId": crawl.archive_id,
        "urlKey": identity.url_key,
    }

    transaction: list[TransactWriteItemTypeDef] = [
        {
            "Put": {
                "TableName": RUNS_TABLE,
                "Item": run_item,
                "ConditionExpression": "attribute_not_exists(#archive_id)",
                "ExpressionAttributeNames": {"#archive_id": "archiveId"},
            }
        },
        {
            "Put": {
                "TableName": FRONTIER_TABLE,
                "Item": {
                    "archiveId": {"S": crawl.archive_id},
                    "urlKey": {"S": identity.url_key},
                    "url": {"S": identity.navigation_url},
                    "navigationUrl": {"S": identity.navigation_url},
                    "fetchUrl": {"S": identity.fetch_url},
                    "discoveryUrl": {"S": identity.discovery_url},
                    "identityVersion": {"N": "1"},
                    "depth": {"N": "0"},
                    "state": {"S": TASK_PENDING},
                },
                "ConditionExpression": "attribute_not_exists(#url_key)",
                "ExpressionAttributeNames": {"#url_key": "urlKey"},
            }
        },
        outbox_put(
            message_id=message_id,
            correlation_id=crawl.archive_id,
            message_type=CAPTURE_PAGE_EVENT,
            occurred_at=occurred_at,
            payload=payload,
            now=now,
        ),
    ]

    client.transact_write_items(TransactItems=transaction)
