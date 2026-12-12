from datetime import UTC, datetime

import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock

from adapters.persistence.dynamodb.capture_tasks import (
    CaptureTaskUnavailable,
    DynamoCaptureTasks,
)
from domain.capture import (
    TASK_COMPLETED,
    TASK_PENDING,
    TASK_RUNNING,
    URL,
    Address,
    CaptureClaim,
    Snapshot,
    Task,
)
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
            "status": {"S": TASK_PENDING},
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
            "status": {"S": TASK_RUNNING},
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
            "status": {"S": TASK_RUNNING},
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
            "status": {"S": TASK_COMPLETED},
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
            "status": {"S": TASK_RUNNING},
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
            "status": {"S": TASK_RUNNING},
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
            "status": {"S": TASK_RUNNING},
            "attempt_id": {"S": "attempt"},
            "fence": {"N": "1"},
            "lease_until": {"N": "100"},
        },
    )

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.renew(claim)


@pytest.mark.integration
async def test_get_task_returns_claimed_task(
    dynamo_capture_tasks: DynamoCaptureTasks, active_capture_claim: CaptureClaim
) -> None:
    task = await dynamo_capture_tasks.get_task(active_capture_claim)

    assert task == Task(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        depth=0,
        status=TASK_RUNNING,
    )


@pytest.mark.integration
async def test_get_task_rejects_missing_task(dynamo_capture_tasks: DynamoCaptureTasks) -> None:
    claim = CaptureClaim("archive", "attempt", URL.of("https://example.com"), 1, 120)

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.get_task(claim)


@pytest.mark.integration
async def test_get_task_rejects_stale_attempt(
    dynamodb: DynamoDBClient, dynamo_capture_tasks: DynamoCaptureTasks
) -> None:
    claim = CaptureClaim(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        attempt_id="old-attempt",
        fence=1,
        lease_until=120,
    )

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": claim.archive_id},
            "url_key": {"S": claim.page_id.key},
            "depth": {"N": "0"},
            "status": {"S": TASK_RUNNING},
            "attempt_id": {"S": "new-attempt"},
            "fence": {"N": "1"},
            "lease_until": {"N": "120"},
        },
    )

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.get_task(claim)


@pytest.mark.integration
async def test_get_task_rejects_stale_fence(
    dynamo_capture_tasks: DynamoCaptureTasks, active_capture_claim: CaptureClaim
) -> None:
    claim = active_capture_claim.update_fence(2)

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.get_task(claim)


@pytest.mark.integration
async def test_get_task_rejects_expired_claim(
    dynamo_capture_tasks: DynamoCaptureTasks,
    active_capture_claim: CaptureClaim,
    capture_clock: SimpleClock,
) -> None:
    capture_clock.advance(20)

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.get_task(active_capture_claim)


@pytest.mark.integration
async def test_get_task_rejects_completed_task(
    dynamodb: DynamoDBClient,
    dynamo_capture_tasks: DynamoCaptureTasks,
) -> None:
    claim = CaptureClaim("archive", "attempt", URL.of("https://example.com"), 1, 120)

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": claim.archive_id},
            "url_key": {"S": claim.page_id.key},
            "depth": {"N": "0"},
            "status": {"S": TASK_COMPLETED},
        },
    )

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.get_task(claim)


@pytest.mark.integration
async def test_release_allows_task_to_be_claimed_again(
    dynamo_capture_tasks: DynamoCaptureTasks, active_capture_claim: CaptureClaim
) -> None:
    await dynamo_capture_tasks.release(active_capture_claim)

    claim = await dynamo_capture_tasks.claim(
        active_capture_claim.archive_id, active_capture_claim.page_id
    )

    assert claim is not None
    assert claim.fence == 2


@pytest.mark.integration
async def test_release_rejects_stale_attempt(
    dynamo_capture_tasks: DynamoCaptureTasks, dynamodb: DynamoDBClient,
) -> None:
    claim = CaptureClaim(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        attempt_id="old-attempt",
        fence=1,
        lease_until=120,
    )

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": claim.archive_id},
            "url_key": {"S": claim.page_id.key},
            "depth": {"N": "0"},
            "status": {"S": TASK_RUNNING},
            "attempt_id": {"S": "new-attempt"},
            "fence": {"N": "1"},
            "lease_until": {"N": "120"},
        },
    )

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.release(claim)


@pytest.mark.integration
async def test_release_rejects_stale_fence(
    dynamo_capture_tasks: DynamoCaptureTasks, active_capture_claim: CaptureClaim
) -> None:
    stale = active_capture_claim.update_fence(0)

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.release(stale)


@pytest.mark.integration
async def test_release_rejects_expired_claim(
    dynamo_capture_tasks: DynamoCaptureTasks,
    active_capture_claim: CaptureClaim,
    capture_clock: SimpleClock,
) -> None:
    capture_clock.advance(20)

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.release(active_capture_claim)


@pytest.mark.integration
async def test_release_rejects_claim_before_renewal(
    dynamo_capture_tasks: DynamoCaptureTasks, active_capture_claim: CaptureClaim
) -> None:
    await dynamo_capture_tasks.renew(active_capture_claim)

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.release(active_capture_claim)


@pytest.mark.integration
async def test_complete_marks_task_completed(
    dynamo_capture_tasks: DynamoCaptureTasks,
    active_capture_claim: CaptureClaim,
    captured_snapshot: Snapshot,
) -> None:
    await dynamo_capture_tasks.complete(active_capture_claim, captured_snapshot, ())

    assert (
        await dynamo_capture_tasks.claim(
            active_capture_claim.archive_id, active_capture_claim.page_id
        )
        is None
    )


@pytest.mark.integration
async def test_complete_rejects_snapshot_from_another_attempt(
    dynamo_capture_tasks: DynamoCaptureTasks,
    active_capture_claim: CaptureClaim,
) -> None:
    snapshot = Snapshot(
        id_="snapshot",
        page_id=active_capture_claim.page_id,
        archive_id=active_capture_claim.archive_id,
        attempt_id="wrong-attempt-id",
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        address=Address.of("https://example.com"),
        warc_artifact_ids=("warc-1",),
    )


    with pytest.raises(ValueError, match="snapshot does not belong to capture attempt"):
        await dynamo_capture_tasks.complete(active_capture_claim, snapshot, ())


@pytest.mark.integration
async def test_complete_rejects_stale_claim(
    dynamo_capture_tasks: DynamoCaptureTasks,
    active_capture_claim: CaptureClaim,
    captured_snapshot: Snapshot,
) -> None:
    stale = active_capture_claim.update_fence(0)

    with pytest.raises(CaptureTaskUnavailable):
        await dynamo_capture_tasks.complete(stale, captured_snapshot, ())
