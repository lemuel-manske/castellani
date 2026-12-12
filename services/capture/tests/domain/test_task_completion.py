from dataclasses import replace

import pytest

from domain.capture import TASK_COMPLETED, TASK_RUNNING, URL, Snapshot, Task, TaskCaptured


def test_complete_marks_running_task_completed(task: Task, snapshot: Snapshot) -> None:
    completed = replace(task, status=TASK_RUNNING).complete(snapshot, ())

    assert completed.status == TASK_COMPLETED


def test_complete_emits_capture_event(task: Task, snapshot: Snapshot) -> None:
    completed = replace(task, status=TASK_RUNNING).complete(snapshot, ("https://example.org/next",))

    assert len(completed.events) == 1
    assert completed.events[0] == TaskCaptured(snapshot, ("https://example.org/next",))


def test_complete_rejects_pending_task(task: Task, snapshot: Snapshot) -> None:
    with pytest.raises(ValueError, match="task is not running"):
        task.complete(snapshot, ())


def test_complete_rejects_snapshot_from_another_archive(task: Task, snapshot: Snapshot) -> None:
    running = replace(task, status=TASK_RUNNING)
    other = replace(snapshot, archive_id="other-archive")

    with pytest.raises(ValueError, match="snapshot does not belong to task"):
        running.complete(other, ())


def test_complete_rejects_snapshot_from_another_page(task: Task, snapshot: Snapshot) -> None:
    running = replace(task, status=TASK_RUNNING)
    other = replace(snapshot, page_id=URL.of("https://example.org/other"))

    with pytest.raises(ValueError, match="snapshot does not belong to task"):
        running.complete(other, ())
