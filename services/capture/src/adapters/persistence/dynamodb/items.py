from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef

from domain.capture import (
    Address,
    Task,
)


def task_from_item(item: dict[str, AttributeValueTypeDef]) -> Task:
    archive_id = item["archive_id"].get("S")
    task_id = item["task_id"].get("S")
    page_id = item["page_id"].get("S")
    address = item["address"].get("S")
    depth = item["depth"].get("N")
    status = item["status"].get("S")
    error_code = item.get("error_code", {}).get("S")

    assert archive_id is not None
    assert task_id is not None
    assert page_id is not None
    assert address is not None
    assert depth is not None
    assert status in ("PENDING", "RUNNING", "COMPLETED", "FAILED")

    return Task(
        id=task_id,
        page_id=page_id,
        archive_id=archive_id,
        address=Address.of(address),
        depth=int(depth),
        status=status,
        error_code=error_code,
    )
