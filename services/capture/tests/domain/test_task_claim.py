from dataclasses import replace

import pytest

from domain.capture import ClaimedTask, PageTask, Task, TaskClaimLostError


@pytest.fixture
def claim() -> ClaimedTask:
    return ClaimedTask(
        task=PageTask("archive-1", "url-1", "https://example.org/", 0),
        attempt_id="attempt-1",
        fence=3,
        lease_until=150,
    )


@pytest.mark.parametrize(("now", "expired"), ((149.999, False), (150, True), (151, True)))
def test_claim_expiration(claim: ClaimedTask, now: float, expired: bool) -> None:
    assert Task.of(claim).is_expired(now) is expired


def test_claim_has_the_same_owner_after_lease_renewal(claim: ClaimedTask) -> None:
    assert Task.of(claim).same_owner_as(replace(claim, lease_until=200)) is True


def test_claim_has_the_same_owner_after_a_depth_correction(claim: ClaimedTask) -> None:
    updated = replace(claim, task=replace(claim.task, depth=2))

    assert Task.of(claim).same_owner_as(updated) is True


@pytest.mark.parametrize(
    ("task", "attempt_id", "fence"),
    (
        (PageTask("archive-2", "url-1", "https://example.org/", 0), "attempt-1", 3),
        (PageTask("archive-1", "url-2", "https://example.org/next", 0), "attempt-1", 3),
        (PageTask("archive-1", "url-1", "https://example.org/", 0), "attempt-2", 3),
        (PageTask("archive-1", "url-1", "https://example.org/", 0), "attempt-1", 4),
    ),
)
def test_claim_rejects_a_different_owner(
    claim: ClaimedTask, task: PageTask, attempt_id: str, fence: int
) -> None:
    other = ClaimedTask(task, attempt_id, fence, claim.lease_until)

    assert Task.of(claim).same_owner_as(other) is False


def test_owner_matching_does_not_imply_a_live_lease(claim: ClaimedTask) -> None:
    expired = replace(claim, lease_until=0)

    assert (
        Task.of(claim).same_owner_as(expired),
        Task.of(expired).is_expired(now=100),
    ) == (True, True)


def test_pending_task_does_not_have_a_claim_owner(claim: ClaimedTask) -> None:
    assert Task(claim.task).same_owner_as(claim) is False


def test_pending_task_has_no_claim_expiration(claim: ClaimedTask) -> None:
    with pytest.raises(TaskClaimLostError):
        Task(claim.task).is_expired(now=100)
