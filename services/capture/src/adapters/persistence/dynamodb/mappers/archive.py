from domain.capture import (
    TASK_CLAIMED,
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_PENDING,
    ArchivePage,
    SnapshotReference,
)

from ..records import FrontierRecord, SnapshotRecord

PAGE_STATUSES = {
    TASK_PENDING: "PENDING",
    TASK_CLAIMED: "RUNNING",
    TASK_COMPLETED: "CAPTURED",
    TASK_FAILED: "FAILED",
}


def page_from_record(record: FrontierRecord) -> ArchivePage:
    try:
        status = PAGE_STATUSES[record.state]
    except KeyError as error:
        raise RuntimeError(f"unknown page state: {record.state}") from error

    return ArchivePage(
        url=record.url,
        status=status,
        snapshot_id=record.snapshot_id or None,
        error_code=record.failure_reason or None,
        captured_at=record.captured_at or None,
        min_depth=record.depth,
        outcome_code=record.outcome_code,
        missing_resources=record.missing_resources,
    )


def snapshot_reference_from_record(record: SnapshotRecord) -> SnapshotReference:
    return SnapshotReference(
        archive_id=record.archive_id,
        snapshot_id=record.snapshot_id,
        url=record.url,
        final_url=record.final_url,
        captured_at=record.captured_at,
        content_type=record.content_type or None,
    )
