import pytest

from adapters.persistence.dynamodb.capture_tasks import DynamoCaptureTasks
from adapters.persistence.dynamodb.task import DynamoTaskStore
from domain.capture import TASK_RUNNING, CaptureClaim, Snapshot, Task, TaskCaptured


@pytest.mark.integration
async def test_find_returns_task(
    task_store: DynamoTaskStore, active_capture_claim: CaptureClaim
) -> None:
    task = await task_store.find(active_capture_claim.archive_id, active_capture_claim.page_id)

    assert task == Task(
        archive_id=active_capture_claim.archive_id,
        page_id=active_capture_claim.page_id,
        depth=0,
        status=TASK_RUNNING,
    )


@pytest.mark.integration
async def test_find_returns_retained_capture_event(
    dynamo_capture_tasks: DynamoCaptureTasks,
    task_store: DynamoTaskStore,
    active_capture_claim: CaptureClaim,
    captured_snapshot: Snapshot,
) -> None:
    await dynamo_capture_tasks.complete(
        active_capture_claim, captured_snapshot, ("https://example.com/next",)
    )

    event = await task_store.find_capture(
        active_capture_claim.archive_id, active_capture_claim.page_id
    )

    assert event == TaskCaptured(captured_snapshot, ("https://example.com/next",))


@pytest.mark.integration
async def test_find_returns_none_for_missing_capture(
    task_store: DynamoTaskStore, active_capture_claim: CaptureClaim
) -> None:
    event = await task_store.find_capture(
        active_capture_claim.archive_id, active_capture_claim.page_id
    )

    assert event is None
