import pytest

from domain.capture import TASK_RUNNING, Snapshot, Task


def test_start_marks_pending_task_running(task: Task) -> None:
    started = task.start()

    assert started.status == TASK_RUNNING


def test_start_rejects_running_task(task: Task) -> None:
    started = task.start()

    with pytest.raises(ValueError, match="task is not pending"):
        started.start()


def test_start_rejects_completed_task(task: Task, snapshot: Snapshot) -> None:
    completed = task.start().complete(snapshot, ())

    with pytest.raises(ValueError, match="task is not pending"):
        completed.start()
