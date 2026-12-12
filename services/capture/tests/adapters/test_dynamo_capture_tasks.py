import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.capture_tasks import (
    CaptureTaskUnavailable,
    DynamoCaptureTasks,
)
from domain.capture import URL, CaptureClaim
from topology.tables import TASK_TABLE


@pytest.mark.integration
async def test_claim_acquires_pending_task(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    url = URL.of("https://example.com")

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": "archive"},
            "url_key": {"S": url.key},
            "depth": {"N": "0"},
            "status": {"S": "PENDING"},
        },
    )

    claim = await dynamo_capture_tasks.claim("archive", url)
    assert claim is not None

    assert claim.archive_id == "archive"
    assert claim.page_id == url
    assert claim.fence == 1
    assert claim.lease_until == 160


@pytest.mark.integration
async def test_claim_rejects_active_task(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    url = URL.of("https://example.com")

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": "archive"},
            "url_key": {"S": url.key},
            "depth": {"N": "0"},
            "status": {"S": "RUNNING"},
            "lease_until": {"N": "110"},
            "fence": {"N": "1"},
        },
    )

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.claim("archive", url)


@pytest.mark.integration
async def test_claim_increments_fence_after_expiry(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    url = URL.of("https://example.com")

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": "archive"},
            "url_key": {"S": url.key},
            "depth": {"N": "0"},
            "status": {"S": "RUNNING"},
            "lease_until": {"N": "100"},
            "fence": {"N": "3"},
        },
    )

    claim = await dynamo_capture_tasks.claim("archive", url)
    assert claim is not None

    assert claim.fence == 4


@pytest.mark.integration
async def test_claim_returns_none_for_completed_task(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    url = URL.of("https://example.com")

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": "archive"},
            "url_key": {"S": url.key},
            "depth": {"N": "0"},
            "status": {"S": "COMPLETED"},
        },
    )

    assert await dynamo_capture_tasks.claim("archive", url) is None


@pytest.mark.integration
async def test_claim_rejects_missing_task(dynamo_capture_tasks: DynamoCaptureTasks) -> None:
    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.claim("archive", URL.of("https://example.com"))


@pytest.mark.integration
async def test_renew_extends_owned_claim(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    claim = CaptureClaim(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        attempt_id="attempt",
        fence=1,
        lease_until=120,
    )

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": "archive"},
            "url_key": {"S": claim.page_id.key},
            "status": {"S": "RUNNING"},
            "attempt_id": {"S": "attempt"},
            "fence": {"N": "1"},
            "lease_until": {"N": "120"},
        },
    )

    renewed = await dynamo_capture_tasks.renew(claim)

    assert renewed == CaptureClaim(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        attempt_id="attempt",
        fence=1,
        lease_until=160,
    )


@pytest.mark.integration
async def test_renew_rejects_stale_attempt(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    claim = CaptureClaim(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        attempt_id="old",
        fence=1,
        lease_until=120,
    )

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": "archive"},
            "url_key": {"S": claim.page_id.key},
            "status": {"S": "RUNNING"},
            "attempt_id": {"S": "new"},
            "fence": {"N": "2"},
            "lease_until": {"N": "120"},
        },
    )

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.renew(claim)


@pytest.mark.integration
async def test_renew_rejects_expired_claim(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    claim = CaptureClaim(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        attempt_id="attempt",
        fence=1,
        lease_until=100,
    )

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": "archive"},
            "url_key": {"S": claim.page_id.key},
            "status": {"S": "RUNNING"},
            "attempt_id": {"S": "attempt"},
            "fence": {"N": "1"},
            "lease_until": {"N": "100"},
        },
    )

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.renew(claim)
