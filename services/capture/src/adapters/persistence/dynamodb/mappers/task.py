from domain.capture import TASK_CLAIMED, TASK_PENDING, ClaimedTask, PageTask
from domain.capture.task import PendingTask, Task

from ..records import FrontierRecord


def page_task_from_record(record: FrontierRecord) -> PageTask:
    return PageTask(
        archive_id=record.archive_id,
        url_key=record.url_key,
        url=record.url,
        depth=record.depth,
    )


def claim_from_record(record: FrontierRecord) -> ClaimedTask:
    if record.attempt_id is None or record.fence is None or record.lease_until is None:
        raise RuntimeError("DynamoDB returned an invalid page-task claim")

    return ClaimedTask(
        task=page_task_from_record(record),
        attempt_id=record.attempt_id,
        fence=record.fence,
        lease_until=record.lease_until,
    )


def unclaimed_task_from_record(record: FrontierRecord) -> Task:
    if record.state == TASK_PENDING:
        return Task.of(PendingTask(page_task_from_record(record)))

    if record.state == TASK_CLAIMED:
        return Task.of(claim_from_record(record))

    raise ValueError("task cannot be failed as unclaimed work")
