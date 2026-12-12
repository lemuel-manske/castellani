import pytest

from domain.capture import TASK_COMPLETED, Snapshot, Task, TaskCaptured


def test_complete_marks_running_task_completed(task: Task, snapshot: Snapshot) -> None:
    completed = task.start() \
        .complete(snapshot, ())

    assert completed.status == TASK_COMPLETED


def test_complete_emits_capture_event(task: Task, snapshot: Snapshot) -> None:
    completed = task.start() \
        .complete(snapshot, ("https://example.org/next",))

    assert len(completed.events) == 1
    assert completed.events[0] == TaskCaptured(snapshot, ("https://example.org/next",))


def test_complete_rejects_pending_task(task: Task, snapshot: Snapshot) -> None:
    with pytest.raises(ValueError, match="task is not running"):
        task.complete(snapshot, ())
