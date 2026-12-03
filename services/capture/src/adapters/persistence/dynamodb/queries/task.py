from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from adapters.serialization import artifact_document
from contracts.messages import (
    CAPTURE_PAGE_EVENT,
    PAGE_CAPTURED_EVENT,
    CapturePagePayload,
    PageCapturedPayload,
)
from domain.capture import (
    ADMISSION_CLOSED,
    ADMISSION_OPEN,
    DEFAULT_AUTH_GENERATION,
    OUTCOME_AUTH_BLOCKED,
    OUTCOME_CAPTURE_FAILED,
    TASK_CLAIMED,
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_PENDING,
    TASK_WAITING_FOR_AUTH,
    ArtifactReference,
    CaptureOutcome,
    DiscoveredPage,
    PageTask,
    TaskClaim,
)
from topology.tables import FRONTIER_TABLE, OUTBOX_TABLE, RUNS_TABLE, SNAPSHOTS_TABLE
from utils.time import utc

from ..values import (
    envelope_matches,
    number_from_item,
    optional_number,
    string_from_item,
)
from .common import fence_condition, outbox_put, transact_write_items, with_cursor

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


@dataclass(frozen=True)
class DiscoveryPlan:
    new_pages: tuple[DiscoveredPage, ...]
    depth_updates: Mapping[str, int]


def page_task_from_item(
    archive_id: str,
    url_key: str,
    item: dict[str, Any],
) -> PageTask:
    return PageTask(
        archive_id=archive_id,
        url_key=url_key,
        url=string_from_item(item, "url"),
        depth=int(number_from_item(item, "depth", default=0)),
    )


def claim_from_item(
    archive_id: str,
    url_key: str,
    item: dict[str, Any],
) -> TaskClaim:
    try:
        task = PageTask(
            archive_id=archive_id,
            url_key=url_key,
            url=string_from_item(item, "url"),
            depth=int(number_from_item(item, "depth")),
        )

        return TaskClaim(
            task=task,
            attempt_id=string_from_item(item, "attemptId"),
            fence=int(number_from_item(item, "fence")),
            lease_until=float(number_from_item(item, "leaseUntil")),
        )
    except (RuntimeError, TypeError, ValueError) as error:
        raise RuntimeError("DynamoDB returned an invalid page-task claim") from error


def read_run(client: DynamoDBClient, archive_id: str) -> dict[str, Any] | None:
    response = client.get_item(
        TableName=RUNS_TABLE,
        Key={"archiveId": {"S": archive_id}},
        ConsistentRead=True,
    )

    item = response.get("Item")

    return item if item else None


def auth_generation_changed(client: DynamoDBClient, archive_id: str, expected: int) -> bool:
    run = read_run(client, archive_id)

    if run is None:
        return False

    current = optional_number(run, "authGeneration")

    return (DEFAULT_AUTH_GENERATION if current is None else current) != expected


def read_frontier(
    client: DynamoDBClient,
    archive_id: str,
    url_key: str,
) -> dict[str, Any] | None:
    response = client.get_item(
        TableName=FRONTIER_TABLE,
        Key={
            "archiveId": {"S": archive_id},
            "urlKey": {"S": url_key},
        },
        ConsistentRead=True,
    )

    item = response.get("Item")

    return item if item else None


def read_page_task(
    client: DynamoDBClient,
    archive_id: str,
    url_key: str,
) -> PageTask | None:
    item = read_frontier(client, archive_id, url_key)

    if item is None:
        return None

    return page_task_from_item(archive_id, url_key, item)


def query_waiting_tasks(
    client: DynamoDBClient,
    archive_id: str,
) -> tuple[tuple[str, str, int, int, str, str], ...]:
    waiting: list[tuple[str, str, int, int, str, str]] = []
    cursor: dict[str, Any] | None = None

    while True:
        request: dict[str, Any] = {
            "TableName": FRONTIER_TABLE,
            "KeyConditionExpression": "archiveId = :archive_id",
            "FilterExpression": "#state = :waiting",
            "ConsistentRead": True,
            "ExpressionAttributeNames": {"#state": "state"},
            "ExpressionAttributeValues": {
                ":archive_id": {"S": archive_id},
                ":waiting": {"S": TASK_WAITING_FOR_AUTH},
            },
        }

        response = client.query(**with_cursor(request, cursor))

        for item in response.get("Items", []):
            waiting.append(
                (
                    string_from_item(item, "urlKey"),
                    string_from_item(item, "attemptId"),
                    int(number_from_item(item, "fence")),
                    int(number_from_item(item, "authGeneration")),
                    string_from_item(item, "url"),
                    string_from_item(item, "failureReason"),
                )
            )

        cursor = response.get("LastEvaluatedKey")

        if not cursor:
            return tuple(waiting)


def read_depth(client: DynamoDBClient, archive_id: str, url_key: str) -> int:
    item = read_frontier(
        client,
        archive_id,
        url_key,
    )

    if item is None:
        raise RuntimeError("page-task disappeared before completion")

    return int(number_from_item(item, "depth", default=0))


def read_outbox(client: DynamoDBClient, message_id: str) -> dict[str, Any] | None:
    response = client.get_item(
        TableName=OUTBOX_TABLE,
        Key={"messageId": {"S": message_id}},
        ConsistentRead=True,
    )

    item = response.get("Item")

    return item if item else None


def claim_task_transaction(
    archive_id: str,
    url_key: str,
    attempt_id: str,
    lease_until: float,
    now: float,
) -> list[dict[str, Any]]:
    return [
        {
            "ConditionCheck": {
                "TableName": RUNS_TABLE,
                "Key": {"archiveId": {"S": archive_id}},
                "ConditionExpression": "#admission = :open",
                "ExpressionAttributeNames": {"#admission": "admission"},
                "ExpressionAttributeValues": {":open": {"S": ADMISSION_OPEN}},
            }
        },
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {
                    "archiveId": {"S": archive_id},
                    "urlKey": {"S": url_key},
                },
                "UpdateExpression": (
                    "SET #state = :claimed, #attempt = :attempt, "
                    "#lease = :lease, #fence = if_not_exists(#fence, :zero) + :one"
                ),
                "ConditionExpression": (
                    "#state = :pending OR (#state = :claimed AND #lease <= :now)"
                ),
                "ExpressionAttributeNames": {
                    "#state": "state",
                    "#attempt": "attemptId",
                    "#lease": "leaseUntil",
                    "#fence": "fence",
                },
                "ExpressionAttributeValues": {
                    ":pending": {"S": TASK_PENDING},
                    ":claimed": {"S": TASK_CLAIMED},
                    ":attempt": {"S": attempt_id},
                    ":lease": {"N": str(lease_until)},
                    ":now": {"N": str(now)},
                    ":zero": {"N": "0"},
                    ":one": {"N": "1"},
                },
            }
        },
    ]


def renew_task_transaction(
    archive_id: str,
    url_key: str,
    attempt_id: str,
    fence: int,
    lease_until: float,
    now: float,
) -> list[dict[str, Any]]:
    condition, names, values = fence_condition(
        attempt_id,
        fence,
        now,
        lease_until,
    )

    return [
        {
            "ConditionCheck": {
                "TableName": RUNS_TABLE,
                "Key": {"archiveId": {"S": archive_id}},
                "ConditionExpression": "#admission = :open",
                "ExpressionAttributeNames": {"#admission": "admission"},
                "ExpressionAttributeValues": {":open": {"S": ADMISSION_OPEN}},
            }
        },
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {
                    "archiveId": {"S": archive_id},
                    "urlKey": {"S": url_key},
                },
                "UpdateExpression": "SET #lease = :lease",
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        },
    ]


def closes_run(run: dict[str, Any]) -> bool:
    return number_from_item(run, "outstandingPages") == 1


def _closure_expression(
    now: float,
    names: dict[str, str],
    values: dict[str, Any],
) -> str:
    names.update(
        {
            "#admission": "admission",
            "#closed_at": "closedAt",
            "#manifest": "manifestStatus",
        }
    )
    values.update(
        {
            ":closed": {"S": ADMISSION_CLOSED},
            ":closed_at": {"S": utc(datetime.fromtimestamp(now, UTC))},
            ":pending": {"S": TASK_PENDING},
        }
    )

    return "SET #admission = :closed, #closed_at = :closed_at, #manifest = :pending "


def completion_run_update(
    archive_id: str,
    auth_generation: int,
    now: float,
    close: bool,
) -> dict[str, Any]:
    names = {
        "#admission": "admission",
        "#outstanding": "outstandingPages",
        "#completed": "completedPages",
        "#auth_generation": "authGeneration",
    }
    values: dict[str, Any] = {
        ":open": {"S": ADMISSION_OPEN},
        ":one": {"N": "1"},
        ":minus_one": {"N": "-1"},
        ":zero": {"N": "0"},
        ":auth_generation": {"N": str(auth_generation)},
    }
    expression = _closure_expression(now, names, values) if close else ""
    expression += "ADD #outstanding :minus_one, #completed :one"
    operator = "=" if close else ">"

    return {
        "Update": {
            "TableName": RUNS_TABLE,
            "Key": {"archiveId": {"S": archive_id}},
            "UpdateExpression": expression,
            "ConditionExpression": (
                f"#admission = :open AND #outstanding {operator} :one "
                "AND (#auth_generation = :auth_generation "
                "OR (:auth_generation = :zero AND attribute_not_exists(#auth_generation)))"
            ),
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": values,
        }
    }


def failure_run_update(archive_id: str, now: float, close: bool) -> dict[str, Any]:
    names = {
        "#admission": "admission",
        "#outstanding": "outstandingPages",
        "#failed": "failedPages",
    }
    values: dict[str, Any] = {
        ":open": {"S": ADMISSION_OPEN},
        ":one": {"N": "1"},
        ":minus_one": {"N": "-1"},
    }
    expression = _closure_expression(now, names, values) if close else ""
    expression += "ADD #outstanding :minus_one, #failed :one"
    operator = "=" if close else ">"

    return {
        "Update": {
            "TableName": RUNS_TABLE,
            "Key": {"archiveId": {"S": archive_id}},
            "UpdateExpression": expression,
            "ConditionExpression": f"#admission = :open AND #outstanding {operator} :one",
            "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": values,
        }
    }


def complete_task_transaction(
    outcome: CaptureOutcome,
    depth: int,
    message_id: str,
    now: float,
    close: bool = False,
) -> list[dict[str, Any]]:
    capture = outcome.capture
    occurred_at = utc(datetime.fromtimestamp(now, UTC))
    captured_at = capture.captured_at

    if captured_at.tzinfo is None:
        captured_at = captured_at.replace(tzinfo=UTC)

    captured_at_text = utc(captured_at)
    artifacts = [artifact_attribute(item) for item in outcome.warc_artifacts]
    snapshot_item: dict[str, Any] = {
        "snapshotId": {"S": outcome.snapshot_id},
        "archiveId": {"S": outcome.archive_id},
        "urlKey": {"S": outcome.url_key},
        "url": {"S": capture.requested_url},
        "finalUrl": {"S": capture.final_url},
        "capturedAt": {"S": captured_at_text},
        "minDepth": {"N": str(depth)},
        "redirectChain": {"L": [{"S": url} for url in capture.redirect_chain]},
        "warcArtifacts": {"L": artifacts},
    }

    if capture.content_type is not None:
        snapshot_item["contentType"] = {"S": capture.content_type}

    if capture.title:
        snapshot_item["title"] = {"S": capture.title}

    if capture.status_code is not None:
        snapshot_item["statusCode"] = {"N": str(capture.status_code)}

    payload: PageCapturedPayload = {
        "archiveId": outcome.archive_id,
        "snapshotId": outcome.snapshot_id,
        "urlKey": outcome.url_key,
        "url": capture.requested_url,
        "finalUrl": capture.final_url,
        "redirectChain": list(capture.redirect_chain),
        "capturedAt": captured_at_text,
        "warcArtifacts": [artifact_document(item) for item in outcome.warc_artifacts],
    }

    if capture.content_type is not None:
        payload["contentType"] = capture.content_type

    condition, names, values = fence_condition(outcome.attempt_id, outcome.fence, now)

    names.update(
        {
            "#snapshot": "snapshotId",
            "#capture_url": "capturedUrl",
            "#final_url": "finalUrl",
            "#captured_at": "capturedAt",
            "#redirects": "redirectChain",
            "#artifacts": "warcArtifacts",
            "#min_depth": "minDepth",
            "#depth": "depth",
            "#outcome": "outcomeCode",
            "#missing": "missingResources",
        }
    )
    values.update(
        {
            ":completed": {"S": TASK_COMPLETED},
            ":snapshot": {"S": outcome.snapshot_id},
            ":capture_url": {"S": capture.requested_url},
            ":final_url": {"S": capture.final_url},
            ":captured_at": {"S": captured_at_text},
            ":redirects": {"L": [{"S": url} for url in capture.redirect_chain]},
            ":artifacts": {"L": artifacts},
            ":min_depth": {"N": str(depth)},
            ":depth": {"N": str(depth)},
            ":outcome": {"S": outcome.outcome_code},
            ":missing": {"L": [{"S": url} for url in outcome.missing_resources]},
        }
    )
    condition += " AND #depth >= :depth"

    return [
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {
                    "archiveId": {"S": outcome.archive_id},
                    "urlKey": {"S": outcome.url_key},
                },
                "UpdateExpression": (
                    "SET #state = :completed, #snapshot = :snapshot, "
                    "#capture_url = :capture_url, #final_url = :final_url, "
                    "#captured_at = :captured_at, #redirects = :redirects, "
                    "#artifacts = :artifacts, #min_depth = :min_depth, "
                    "#outcome = :outcome, #missing = :missing "
                    "REMOVE #attempt, #lease"
                ),
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        },
        completion_run_update(outcome.archive_id, outcome.auth_generation, now, close),
        {
            "Put": {
                "TableName": SNAPSHOTS_TABLE,
                "Item": snapshot_item,
                "ConditionExpression": "attribute_not_exists(#snapshot_id)",
                "ExpressionAttributeNames": {"#snapshot_id": "snapshotId"},
            }
        },
        outbox_put(
            message_id=message_id,
            correlation_id=outcome.archive_id,
            message_type=PAGE_CAPTURED_EVENT,
            occurred_at=occurred_at,
            payload=payload,
            now=now,
        ),
    ]


def admit_discoveries_transaction(
    claim: TaskClaim,
    plan: DiscoveryPlan,
    links: tuple[str, ...],
    message_ids: Mapping[str, str],
    admitted: int,
    auth_generation: int,
    expected_parent_depth: int,
    now: float,
) -> list[dict[str, Any]]:
    archive_id = claim.task.archive_id
    occurred_at = utc(datetime.fromtimestamp(now, UTC))
    condition, names, values = fence_condition(claim.attempt_id, claim.fence, now)
    parent_condition = f"{condition} AND #depth = :expected_depth"
    parent_names = {**names, "#depth": "depth"}
    parent_values = {**values, ":expected_depth": {"N": str(expected_parent_depth)}}

    if links:
        parent_names["#links"] = "outgoingLinks"
        parent_values[":links"] = {"SS": list(links)}

        items: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": FRONTIER_TABLE,
                    "Key": {
                        "archiveId": {"S": archive_id},
                        "urlKey": {"S": claim.task.url_key},
                    },
                    "UpdateExpression": "ADD #links :links",
                    "ConditionExpression": parent_condition,
                    "ExpressionAttributeNames": parent_names,
                    "ExpressionAttributeValues": parent_values,
                }
            }
        ]
    else:
        items = [
            {
                "ConditionCheck": {
                    "TableName": FRONTIER_TABLE,
                    "Key": {
                        "archiveId": {"S": archive_id},
                        "urlKey": {"S": claim.task.url_key},
                    },
                    "ConditionExpression": parent_condition,
                    "ExpressionAttributeNames": parent_names,
                    "ExpressionAttributeValues": parent_values,
                }
            }
        ]

    for url_key, depth in plan.depth_updates.items():
        items.append(
            {
                "Update": {
                    "TableName": FRONTIER_TABLE,
                    "Key": {
                        "archiveId": {"S": archive_id},
                        "urlKey": {"S": url_key},
                    },
                    "UpdateExpression": "SET #depth = :depth",
                    "ConditionExpression": "#depth > :depth",
                    "ExpressionAttributeNames": {"#depth": "depth"},
                    "ExpressionAttributeValues": {":depth": {"N": str(depth)}},
                }
            }
        )

    for page in plan.new_pages:
        url_key = page.identity.url_key

        items.extend(
            [
                {
                    "Put": {
                        "TableName": FRONTIER_TABLE,
                        "Item": {
                            "archiveId": {"S": archive_id},
                            "urlKey": {"S": url_key},
                            "url": {"S": page.identity.navigation_url},
                            "navigationUrl": {"S": page.identity.navigation_url},
                            "fetchUrl": {"S": page.identity.fetch_url},
                            "discoveryUrl": {"S": page.identity.discovery_url},
                            "identityVersion": {"N": "1"},
                            "depth": {"N": str(page.depth)},
                            "state": {"S": TASK_PENDING},
                        },
                        "ConditionExpression": "attribute_not_exists(#url_key)",
                        "ExpressionAttributeNames": {"#url_key": "urlKey"},
                    }
                },
                outbox_put(
                    message_id=message_ids[url_key],
                    correlation_id=archive_id,
                    message_type=CAPTURE_PAGE_EVENT,
                    occurred_at=occurred_at,
                    payload={"archiveId": archive_id, "urlKey": url_key},
                    now=now,
                ),
            ]
        )

    run_names = {
        "#admission": "admission",
        "#admitted": "admittedPages",
        "#maximum": "maxPages",
        "#outstanding": "outstandingPages",
        "#auth_generation": "authGeneration",
    }
    run_values: dict[str, Any] = {
        ":open": {"S": ADMISSION_OPEN},
        ":zero": {"N": "0"},
        ":auth_generation": {"N": str(auth_generation)},
    }
    run_condition = (
        "#admission = :open AND "
        "(#auth_generation = :auth_generation "
        "OR (:auth_generation = :zero AND attribute_not_exists(#auth_generation)))"
    )

    if plan.new_pages:
        count = len(plan.new_pages)
        run_values.update(
            {
                ":old_admitted": {"N": str(admitted)},
                ":new_admitted": {"N": str(admitted + count)},
                ":count": {"N": str(count)},
            }
        )
        run_condition += " AND #admitted = :old_admitted AND :new_admitted <= #maximum"

        items.append(
            {
                "Update": {
                    "TableName": RUNS_TABLE,
                    "Key": {"archiveId": {"S": archive_id}},
                    "UpdateExpression": (
                        "SET #admitted = :new_admitted, #outstanding = #outstanding + :count"
                    ),
                    "ConditionExpression": run_condition,
                    "ExpressionAttributeNames": run_names,
                    "ExpressionAttributeValues": run_values,
                }
            }
        )
    else:
        items.append(
            {
                "ConditionCheck": {
                    "TableName": RUNS_TABLE,
                    "Key": {"archiveId": {"S": archive_id}},
                    "ConditionExpression": run_condition,
                    "ExpressionAttributeNames": {
                        "#admission": "admission",
                        "#auth_generation": "authGeneration",
                    },
                    "ExpressionAttributeValues": {
                        ":open": {"S": ADMISSION_OPEN},
                        ":zero": {"N": "0"},
                        ":auth_generation": {"N": str(auth_generation)},
                    },
                }
            }
        )

    return items


def release_task_transaction(
    claim: TaskClaim,
    message_id: str,
    now: float,
) -> list[dict[str, Any]]:
    occurred_at = utc(datetime.fromtimestamp(now, UTC))
    payload: CapturePagePayload = {
        "archiveId": claim.task.archive_id,
        "urlKey": claim.task.url_key,
    }
    condition, names, values = fence_condition(claim.attempt_id, claim.fence, now)
    values = {":pending": {"S": TASK_PENDING}, **values}

    return [
        {
            "ConditionCheck": {
                "TableName": RUNS_TABLE,
                "Key": {"archiveId": {"S": claim.task.archive_id}},
                "ConditionExpression": "#admission = :open",
                "ExpressionAttributeNames": {"#admission": "admission"},
                "ExpressionAttributeValues": {":open": {"S": ADMISSION_OPEN}},
            }
        },
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {
                    "archiveId": {"S": claim.task.archive_id},
                    "urlKey": {"S": claim.task.url_key},
                },
                "UpdateExpression": "SET #state = :pending REMOVE #attempt, #lease",
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        },
        outbox_put(
            message_id=message_id,
            correlation_id=claim.task.archive_id,
            message_type=CAPTURE_PAGE_EVENT,
            occurred_at=occurred_at,
            payload=payload,
            now=now,
        ),
    ]


def wait_for_auth_transaction(
    claim: TaskClaim,
    generation: int,
    reason_code: str,
    message: str,
    now: float,
    require_current_generation: bool = False,
) -> list[dict[str, Any]]:
    condition, names, values = fence_condition(claim.attempt_id, claim.fence, now)

    names.update(
        {
            "#reason": "failureReason",
            "#message": "failureMessage",
            "#generation": "authGeneration",
            "#outcome": "outcomeCode",
        }
    )
    values.update(
        {
            ":waiting": {"S": TASK_WAITING_FOR_AUTH},
            ":reason": {"S": reason_code},
            ":message": {"S": message},
            ":generation": {"N": str(generation)},
            ":outcome": {"S": OUTCOME_AUTH_BLOCKED},
        }
    )

    run_condition: dict[str, Any] = {
        "TableName": RUNS_TABLE,
        "Key": {"archiveId": {"S": claim.task.archive_id}},
        "ConditionExpression": "#admission = :open",
        "ExpressionAttributeNames": {"#admission": "admission"},
        "ExpressionAttributeValues": {":open": {"S": ADMISSION_OPEN}},
    }

    if require_current_generation:
        run_condition["ConditionExpression"] += " AND authGeneration = :generation"
        run_condition["ExpressionAttributeValues"][":generation"] = values[":generation"]

    return [
        {"ConditionCheck": run_condition},
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {
                    "archiveId": {"S": claim.task.archive_id},
                    "urlKey": {"S": claim.task.url_key},
                },
                "UpdateExpression": (
                    "SET #state = :waiting, #reason = :reason, "
                    "#message = :message, #generation = :generation, "
                    "#outcome = :outcome REMOVE #lease"
                ),
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        },
    ]


def reactivate_waiting_transaction(
    archive_id: str,
    url_key: str,
    attempt_id: str,
    fence: int,
    generation: int,
    message_id: str,
    now: float,
) -> list[dict[str, Any]]:
    occurred_at = utc(datetime.fromtimestamp(now, UTC))
    payload: CapturePagePayload = {"archiveId": archive_id, "urlKey": url_key}

    return [
        {
            "ConditionCheck": {
                "TableName": RUNS_TABLE,
                "Key": {"archiveId": {"S": archive_id}},
                "ConditionExpression": "#admission = :open",
                "ExpressionAttributeNames": {"#admission": "admission"},
                "ExpressionAttributeValues": {":open": {"S": ADMISSION_OPEN}},
            }
        },
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {
                    "archiveId": {"S": archive_id},
                    "urlKey": {"S": url_key},
                },
                "UpdateExpression": (
                    "SET #state = :pending REMOVE "
                    "#attempt, #lease, #reason, #message, #generation, #outcome"
                ),
                "ConditionExpression": (
                    "#state = :waiting AND #generation <= :generation "
                    "AND #attempt = :attempt AND #fence = :fence"
                ),
                "ExpressionAttributeNames": {
                    "#state": "state",
                    "#attempt": "attemptId",
                    "#fence": "fence",
                    "#lease": "leaseUntil",
                    "#reason": "failureReason",
                    "#message": "failureMessage",
                    "#generation": "authGeneration",
                    "#outcome": "outcomeCode",
                },
                "ExpressionAttributeValues": {
                    ":waiting": {"S": TASK_WAITING_FOR_AUTH},
                    ":pending": {"S": TASK_PENDING},
                    ":generation": {"N": str(generation)},
                    ":attempt": {"S": attempt_id},
                    ":fence": {"N": str(fence)},
                },
            }
        },
        outbox_put(
            message_id=message_id,
            correlation_id=archive_id,
            message_type=CAPTURE_PAGE_EVENT,
            occurred_at=occurred_at,
            payload=payload,
            now=now,
        ),
    ]


def decline_waiting_transaction(
    archive_id: str,
    url_key: str,
    reason_code: str,
    message: str,
    now: float,
    close: bool,
) -> list[dict[str, Any]]:
    return [
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {"archiveId": {"S": archive_id}, "urlKey": {"S": url_key}},
                "UpdateExpression": (
                    "SET #state = :failed, #reason = :reason, "
                    "#message = :message, #outcome = :outcome "
                    "REMOVE #attempt, #lease, #generation"
                ),
                "ConditionExpression": "#state = :waiting",
                "ExpressionAttributeNames": {
                    "#state": "state",
                    "#attempt": "attemptId",
                    "#lease": "leaseUntil",
                    "#generation": "authGeneration",
                    "#reason": "failureReason",
                    "#message": "failureMessage",
                    "#outcome": "outcomeCode",
                },
                "ExpressionAttributeValues": {
                    ":waiting": {"S": TASK_WAITING_FOR_AUTH},
                    ":failed": {"S": TASK_FAILED},
                    ":reason": {"S": reason_code},
                    ":message": {"S": message},
                    ":outcome": {"S": OUTCOME_AUTH_BLOCKED},
                },
            }
        },
        failure_run_update(archive_id, now, close),
    ]


def finish_task(
    client: DynamoDBClient,
    archive_id: str,
    url_key: str,
    attempt_id: str,
    fence: int,
    state: str,
    reason_code: str | None,
    message: str | None,
    now: float,
    close: bool = False,
) -> None:
    condition, names, values = fence_condition(attempt_id, fence, now)
    names["#outcome"] = "outcomeCode"
    values[":state"] = {"S": state}
    values[":outcome"] = {"S": OUTCOME_CAPTURE_FAILED}
    update = "SET #state = :state, #outcome = :outcome REMOVE #attempt, #lease"

    if reason_code is not None and message is not None:
        names.update({"#reason": "failureReason", "#message": "failureMessage"})
        values.update(
            {
                ":reason": {"S": reason_code},
                ":message": {"S": message},
            }
        )
        update = (
            "SET #state = :state, #outcome = :outcome, "
            "#reason = :reason, #message = :message REMOVE #attempt, #lease"
        )

    transaction: list[dict[str, Any]] = [
        {
            "Update": {
                "TableName": FRONTIER_TABLE,
                "Key": {"archiveId": {"S": archive_id}, "urlKey": {"S": url_key}},
                "UpdateExpression": update,
                "ConditionExpression": condition,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": values,
            }
        },
        failure_run_update(archive_id, now, close),
    ]

    transact_write_items(client, transaction)


def finish_pending_task(
    client: DynamoDBClient,
    archive_id: str,
    url_key: str,
    reason_code: str,
    message: str,
    now: float,
    close: bool = False,
) -> None:
    transact_write_items(
        client,
        [
            {
                "Update": {
                    "TableName": FRONTIER_TABLE,
                    "Key": {
                        "archiveId": {"S": archive_id},
                        "urlKey": {"S": url_key},
                    },
                    "UpdateExpression": (
                        "SET #state = :state, #outcome = :outcome, "
                        "#reason = :reason, #message = :message "
                        "REMOVE #attempt, #fence, #lease"
                    ),
                    "ConditionExpression": (
                        "#state = :pending OR (#state = :claimed AND #lease <= :now)"
                    ),
                    "ExpressionAttributeNames": {
                        "#state": "state",
                        "#outcome": "outcomeCode",
                        "#reason": "failureReason",
                        "#message": "failureMessage",
                        "#attempt": "attemptId",
                        "#fence": "fence",
                        "#lease": "leaseUntil",
                    },
                    "ExpressionAttributeValues": {
                        ":state": {"S": TASK_FAILED},
                        ":outcome": {"S": OUTCOME_CAPTURE_FAILED},
                        ":reason": {"S": reason_code},
                        ":message": {"S": message},
                        ":pending": {"S": TASK_PENDING},
                        ":claimed": {"S": TASK_CLAIMED},
                        ":now": {"N": str(now)},
                    },
                }
            },
            failure_run_update(archive_id, now, close),
        ],
    )


def is_page_captured_message(
    item: dict[str, Any],
    archive_id: str,
    snapshot_id: str,
) -> bool:
    return envelope_matches(
        item,
        PAGE_CAPTURED_EVENT,
        archive_id,
        {
            "archiveId": {"S": archive_id},
            "snapshotId": {"S": snapshot_id},
        },
    )


def is_release_message(item: dict[str, Any], claim: TaskClaim) -> bool:
    return envelope_matches(
        item,
        CAPTURE_PAGE_EVENT,
        claim.task.archive_id,
        {
            "archiveId": {"S": claim.task.archive_id},
            "urlKey": {"S": claim.task.url_key},
        },
    )


def artifact_attribute(artifact: ArtifactReference) -> dict[str, Any]:
    values: dict[str, Any] = {
        "bucket": {"S": artifact.bucket},
        "key": {"S": artifact.key},
        "sha256": {"S": artifact.sha256},
        "sizeBytes": {"N": str(artifact.size_bytes)},
    }

    return {"M": values}
