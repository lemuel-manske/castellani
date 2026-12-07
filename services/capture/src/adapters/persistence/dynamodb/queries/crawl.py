from __future__ import annotations

from typing import TYPE_CHECKING, Any

from domain.capture.crawl import ADMISSION_CLOSED, ADMISSION_OPEN, ClosedCrawl, StartedCrawl
from topology.tables import RUNS_TABLE

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.type_defs import TransactWriteItemTypeDef


def crawl_progress_update(
    previous: StartedCrawl,
    updated: StartedCrawl | ClosedCrawl,
) -> TransactWriteItemTypeDef:
    if updated == previous:
        return {
            "ConditionCheck": {
                "TableName": RUNS_TABLE,
                "Key": {"archiveId": {"S": previous.archive_id}},
                "ConditionExpression": "#admission = :open",
                "ExpressionAttributeNames": {"#admission": "admission"},
                "ExpressionAttributeValues": {":open": {"S": ADMISSION_OPEN}},
            }
        }

    names = {
        "#admission": "admission",
        "#admitted": "admittedPages",
        "#outstanding": "outstandingPages",
        "#completed": "completedPages",
        "#failed": "failedPages",
    }
    values: dict[str, Any] = {
        ":open": {"S": ADMISSION_OPEN},
        ":expected_admitted": {"N": str(previous.admitted_pages)},
        ":expected_outstanding": {"N": str(previous.outstanding_pages)},
        ":expected_completed": {"N": str(previous.completed_pages)},
        ":expected_failed": {"N": str(previous.failed_pages)},
        ":outstanding": {"N": str(updated.outstanding_pages)},
        ":completed": {"N": str(updated.completed_pages)},
        ":failed": {"N": str(updated.failed_pages)},
        ":admitted": {"N": str(updated.admitted_pages)},
    }
    expression = (
        "SET #admitted = :admitted, #outstanding = :outstanding, "
        "#completed = :completed, #failed = :failed"
    )
    condition = (
        "#admission = :open AND #admitted = :expected_admitted "
        "AND #outstanding = :expected_outstanding "
        "AND #completed = :expected_completed AND #failed = :expected_failed"
    )

    if updated.admitted_pages > previous.admitted_pages:
        names["#maximum"] = "maxPages"
        condition += " AND :admitted <= #maximum"

    if isinstance(updated, ClosedCrawl):
        expression += ", #admission = :closed, #closed_at = :closed_at, #manifest = :manifest"
        names.update({"#closed_at": "closedAt", "#manifest": "manifestStatus"})
        values.update(
            {
                ":closed": {"S": ADMISSION_CLOSED},
                ":closed_at": {"S": updated.closed_at},
                ":manifest": {"S": updated.manifest_status},
            }
        )

    return {
        "Update": {
            "TableName": RUNS_TABLE,
            "Key": {"archiveId": {"S": previous.archive_id}},
            "UpdateExpression": expression,
            "ConditionExpression": condition,
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": values,
        }
    }
