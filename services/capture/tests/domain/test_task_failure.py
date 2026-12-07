import pytest

from domain.capture import ClaimedTask, PageTask
from domain.capture.task import FailedTask, Task, TaskNotFailable


@pytest.fixture
def task() -> PageTask:
    return PageTask("archive-1", "url-1", "https://example.org/", 0)


def test_unclaimed_pending_task_can_fail(task: PageTask) -> None:
    pending = Task(task)

    assert pending.fail_unclaimed(100, "dead-lettered", "delivery exhausted") == FailedTask(
        task, "dead-lettered", "delivery exhausted"
    )

    assert pending.state == FailedTask(task, "dead-lettered", "delivery exhausted")


@pytest.mark.parametrize("now", (100, 101))
def test_unclaimed_expired_task_can_fail(task: PageTask, now: float) -> None:
    claimed = Task.of(ClaimedTask(task, "attempt-1", 1, lease_until=100))

    assert claimed.fail_unclaimed(now, "dead-lettered", "delivery exhausted") == FailedTask(
        task, "dead-lettered", "delivery exhausted"
    )


def test_unclaimed_live_task_cannot_fail(task: PageTask) -> None:
    claim = ClaimedTask(task, "attempt-1", 1, lease_until=100)
    claimed = Task.of(claim)

    with pytest.raises(TaskNotFailable):
        claimed.fail_unclaimed(99, "dead-lettered", "delivery exhausted")

    assert claimed.state is claim


def test_terminal_task_cannot_be_failed_again(task: PageTask) -> None:
    entity = Task(task)
    failed = entity.fail_unclaimed(100, "dead-lettered", "delivery exhausted")

    with pytest.raises(TaskNotFailable):
        entity.fail_unclaimed(101, "other", "another failure")

    assert entity.state is failed
