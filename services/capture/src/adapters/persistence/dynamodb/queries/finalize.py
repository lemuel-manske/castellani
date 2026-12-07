from __future__ import annotations

from typing import TYPE_CHECKING, Any

from adapters.serialization import artifact_reference
from contracts.messages import CRAWL_COMPLETED_EVENT, CrawlCompletedPayload
from contracts.types import ArtifactReferenceContract
from domain.capture import (
    ADMISSION_CLOSED,
    MANIFEST_PENDING,
    MANIFEST_PUBLISHED,
    PACKAGE_PENDING,
    TASK_COMPLETED,
    TASK_FAILED,
    URL,
    ManifestFailure,
    ManifestRun,
    ManifestSnapshot,
    ManifestSource,
)
from topology.tables import FRONTIER_TABLE, RUNS_TABLE, SNAPSHOTS_TABLE

from ..records import (
    FrontierRecord,
    OutboxRecord,
    RunRecord,
    SnapshotRecord,
    decode_frontier,
    decode_run,
    decode_snapshot,
)
from .common import envelope_matches, outbox_put, with_cursor

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

_PAGE_SIZE = 100
_BATCH_SIZE = 100


def pending_manifest_archives(client: DynamoDBClient) -> tuple[str, ...]:
    request: dict[str, Any] = {
        "TableName": RUNS_TABLE,
        "ProjectionExpression": "archiveId",
        "FilterExpression": "#admission = :closed AND #manifest = :pending",
        "ExpressionAttributeNames": {
            "#admission": "admission",
            "#manifest": "manifestStatus",
        },
        "ExpressionAttributeValues": {
            ":closed": {"S": ADMISSION_CLOSED},
            ":pending": {"S": MANIFEST_PENDING},
        },
        "Limit": _PAGE_SIZE,
    }

    archive_ids: list[str] = []
    cursor: dict[str, Any] | None = None

    while True:
        response = client.scan(**with_cursor(request, cursor))

        for item in response.get("Items", []):
            archive_id = decode_run(item).archive_id

            if archive_id:
                archive_ids.append(archive_id)

        cursor = response.get("LastEvaluatedKey")

        if not cursor:
            return tuple(archive_ids)


def query_snapshots_for_frontier(
    client: DynamoDBClient,
    frontier: list[FrontierRecord],
) -> list[SnapshotRecord]:
    snapshot_ids = [item.snapshot_id for item in frontier if item.snapshot_id is not None]

    items: list[SnapshotRecord] = []

    for start in range(0, len(snapshot_ids), _BATCH_SIZE):
        batch = snapshot_ids[start : start + _BATCH_SIZE]
        request: dict[str, Any] = {
            "RequestItems": {
                SNAPSHOTS_TABLE: {
                    "Keys": [{"snapshotId": {"S": snapshot_id}} for snapshot_id in batch],
                    "ConsistentRead": True,
                }
            }
        }

        while True:
            response = client.batch_get_item(**request)

            items.extend(
                decode_snapshot(item)
                for item in response.get("Responses", {}).get(SNAPSHOTS_TABLE, [])
            )

            remaining = response.get("UnprocessedKeys", {}).get(SNAPSHOTS_TABLE)

            if not remaining or not remaining.get("Keys"):
                break

            request = {"RequestItems": {SNAPSHOTS_TABLE: remaining}}

    return sorted(
        items,
        key=lambda item: (item.captured_at, item.snapshot_id),
    )


def query_frontier(client: DynamoDBClient, archive_id: str) -> list[FrontierRecord]:
    request: dict[str, Any] = {
        "TableName": FRONTIER_TABLE,
        "KeyConditionExpression": "#archive_id = :archive_id",
        "ExpressionAttributeNames": {"#archive_id": "archiveId"},
        "ExpressionAttributeValues": {":archive_id": {"S": archive_id}},
        "Limit": _PAGE_SIZE,
        "ConsistentRead": True,
    }

    items: list[FrontierRecord] = []
    cursor: dict[str, Any] | None = None

    while True:
        response = client.query(**with_cursor(request, cursor))

        items.extend(decode_frontier(item) for item in response.get("Items", []))

        cursor = response.get("LastEvaluatedKey")

        if not cursor:
            return items


def seed_succeeded(run: RunRecord, frontier: list[FrontierRecord]) -> bool:
    if run.seed_url is None:
        raise RuntimeError("DynamoDB run record has an invalid seedUrl")

    seed_key = URL.of(run.seed_url).url_key

    return any(item.url_key == seed_key and item.state == TASK_COMPLETED for item in frontier)


def manifest_source(
    run: RunRecord,
    snapshots: list[SnapshotRecord],
    frontier: list[FrontierRecord],
) -> ManifestSource:
    depths = {item.url_key: item.depth for item in frontier}

    if run.seed_url is None or run.closed_at is None:
        raise RuntimeError("DynamoDB run record has incomplete manifest facts")

    return ManifestSource(
        run=ManifestRun(
            archive_id=run.archive_id,
            seed_url=run.seed_url,
            closed_at=run.closed_at,
            normalizer_version=run.normalizer_version,
            collection_id=run.collection_id,
        ),
        snapshots=tuple(snapshot_from_record(item, depths.get(item.url_key)) for item in snapshots),
        failures=tuple(
            failure for item in frontier if (failure := failure_from_record(item)) is not None
        ),
        seed_succeeded=seed_succeeded(run, frontier),
    )


def snapshot_from_record(record: SnapshotRecord, depth: int | None) -> ManifestSnapshot:
    return ManifestSnapshot(
        snapshot_id=record.snapshot_id,
        url_key=record.url_key,
        url=record.url,
        final_url=record.final_url,
        captured_at=record.captured_at,
        warc_artifacts=tuple(artifact_reference(ref) for ref in record.warc_artifacts),
        redirect_chain=record.redirect_chain,
        min_depth=depth if depth is not None else record.min_depth,
        content_type=record.content_type,
    )


def failure_from_record(record: FrontierRecord) -> ManifestFailure | None:
    if record.state != TASK_FAILED:
        return None

    return ManifestFailure(
        url_key=record.url_key,
        reason_code=record.failure_reason or "capture_failed",
    )


def is_crawl_completed_message(
    item: OutboxRecord,
    archive_id: str,
    manifest_digest: str,
) -> bool:
    return envelope_matches(
        item,
        CRAWL_COMPLETED_EVENT,
        archive_id,
        {
            "archiveId": archive_id,
            "manifestDigest": manifest_digest,
        },
    )


def is_published_manifest(item: RunRecord, digest: str) -> bool:
    return item.manifest_status == MANIFEST_PUBLISHED and item.manifest_digest == digest


def finalize_transaction(
    client: DynamoDBClient,
    archive_id: str,
    artifact: ArtifactReferenceContract,
    digest: str,
    occurred_at: str,
    message_id: str,
    now: float,
    seed_ok: bool,
    captured_count: int,
    failed_count: int,
) -> None:
    payload: CrawlCompletedPayload = {
        "archiveId": archive_id,
        "manifest": artifact,
        "manifestDigest": digest,
        "seedSucceeded": seed_ok,
        "capturedCount": captured_count,
        "failedCount": failed_count,
    }

    update_expression = "SET #status = :published, #key = :key, #digest = :digest"
    names: dict[str, Any] = {
        "#status": "manifestStatus",
        "#key": "manifestKey",
        "#digest": "manifestDigest",
    }
    values: dict[str, Any] = {
        ":pending": {"S": MANIFEST_PENDING},
        ":published": {"S": MANIFEST_PUBLISHED},
        ":key": {"S": artifact["key"]},
        ":digest": {"S": digest},
    }

    if seed_ok:
        update_expression += ", #package_status = :package_pending"
        names["#package_status"] = "packageStatus"
        values[":package_pending"] = {"S": PACKAGE_PENDING}

    client.transact_write_items(
        TransactItems=[
            {
                "Update": {
                    "TableName": RUNS_TABLE,
                    "Key": {"archiveId": {"S": archive_id}},
                    "UpdateExpression": update_expression,
                    "ConditionExpression": "#status = :pending",
                    "ExpressionAttributeNames": names,
                    "ExpressionAttributeValues": values,
                }
            },
            outbox_put(
                message_id=message_id,
                correlation_id=archive_id,
                message_type=CRAWL_COMPLETED_EVENT,
                occurred_at=occurred_at,
                payload=payload,
                now=now,
            ),
        ]
    )
