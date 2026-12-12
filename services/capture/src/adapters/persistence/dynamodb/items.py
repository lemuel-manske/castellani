from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef

from domain.capture import (
    CaptureClaim,
    Task,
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


def task_from_item(item: dict[str, AttributeValueTypeDef]) -> Task:
    archive_id = item["archive_id"].get("S")
    page_id = item["url_key"].get("S")
    depth = item["depth"].get("N")
    status = item["status"].get("S")
    error_code = item.get("error_code", {}).get("S")

    assert archive_id is not None
    assert page_id is not None
    assert depth is not None
    assert status in ("PENDING", "RUNNING", "COMPLETED", "FAILED")

    return Task(
        archive_id=archive_id,
        page_id=page_id_from_key(page_id),
        depth=int(depth),
        status=status,
        error_code=error_code,
    )
