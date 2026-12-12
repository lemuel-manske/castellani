from datetime import datetime

from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef

from domain.capture import (
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_PENDING,
    TASK_RUNNING,
    Address,
    CaptureClaim,
    Snapshot,
    Task,
    TaskCaptured,
)
from domain.capture.page import page_id_from_key


def claim_from_item(item: dict[str, AttributeValueTypeDef]) -> CaptureClaim:
    archive_id = item["archive_id"].get("S")
    page_id = item["url_key"].get("S")
    attempt_id = item["attempt_id"].get("S")
    fence = item["fence"].get("N")
    lease_until = item["lease_until"].get("N")

    assert archive_id is not None
    assert page_id is not None
    assert attempt_id is not None
    assert fence is not None
    assert lease_until is not None

    return CaptureClaim(
        archive_id=archive_id,
        page_id=page_id_from_key(page_id),
        attempt_id=attempt_id,
        fence=int(fence),
        lease_until=float(lease_until),
    )


def task_captured_to_item(event: TaskCaptured) -> AttributeValueTypeDef:
    snapshot = event.snapshot

    return {
        "M": {
            "snapshot_id": {"S": snapshot.id_},
            "archive_id": {"S": snapshot.archive_id},
            "page_id": {"S": snapshot.page_id.key},
            "attempt_id": {"S": snapshot.attempt_id},
            "captured_at": {"S": snapshot.captured_at.isoformat()},
            "address": {
                "M": {
                    "discovery_url": {"S": snapshot.address.discovery_url},
                    "fetch_url": {"S": snapshot.address.fetch_url},
                    "navigation_url": {"S": snapshot.address.navigation_url},
                }
            },
            "warc_artifact_ids": {"L": [{"S": id_} for id_ in snapshot.warc_artifact_ids]},
            "missing_resources": {"L": [{"S": url} for url in snapshot.missing_resources]},
            "outgoing_links": {"L": [{"S": url} for url in event.outgoing_links]},
        }
    }


def task_captured_from_item(item: AttributeValueTypeDef) -> TaskCaptured:
    values = item.get("M")
    assert values is not None

    snapshot_id = values["snapshot_id"].get("S")
    archive_id = values["archive_id"].get("S")
    page_id = values["page_id"].get("S")
    attempt_id = values["attempt_id"].get("S")
    captured_at = values["captured_at"].get("S")
    address = values["address"].get("M")
    warcs = values["warc_artifact_ids"].get("L")
    missing = values["missing_resources"].get("L")
    links = values["outgoing_links"].get("L")

    assert snapshot_id is not None
    assert archive_id is not None
    assert page_id is not None
    assert attempt_id is not None
    assert captured_at is not None
    assert address is not None
    assert warcs is not None
    assert missing is not None
    assert links is not None

    discovery_url = address["discovery_url"].get("S")
    fetch_url = address["fetch_url"].get("S")
    navigation_url = address["navigation_url"].get("S")

    assert discovery_url is not None
    assert fetch_url is not None
    assert navigation_url is not None

    def strings(items: list[AttributeValueTypeDef]) -> tuple[str, ...]:
        result: list[str] = []

        for value in items:
            text = value.get("S")
            assert text is not None
            result.append(text)

        return tuple(result)

    snapshot = Snapshot(
        id_=snapshot_id,
        archive_id=archive_id,
        page_id=page_id_from_key(page_id),
        attempt_id=attempt_id,
        captured_at=datetime.fromisoformat(captured_at),
        address=Address(discovery_url, fetch_url, navigation_url),
        warc_artifact_ids=strings(warcs),
        missing_resources=strings(missing),
    )

    return TaskCaptured(snapshot, strings(links))


def task_from_item(item: dict[str, AttributeValueTypeDef]) -> Task:
    archive_id = item["archive_id"].get("S")
    page_id = item["url_key"].get("S")
    depth = item["depth"].get("N")
    status = item["status"].get("S")
    error_code = item.get("error_code", {}).get("S")

    assert archive_id is not None
    assert page_id is not None
    assert depth is not None
    assert status in (TASK_PENDING, TASK_RUNNING, TASK_COMPLETED, TASK_FAILED)

    return Task(
        archive_id=archive_id,
        page_id=page_id_from_key(page_id),
        depth=int(depth),
        status=status,
        error_code=error_code,
    )
