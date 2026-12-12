from datetime import UTC, datetime

import pytest

from domain.capture import CrawlFrontier, CrawlScope


def test_frontier_cannot_close_with_outstanding_pages(scope: CrawlScope) -> None:
    with pytest.raises(ValueError, match="a closed frontier cannot have outstanding pages"):
        CrawlFrontier(
            "frontier-1", "archive-1", scope, 2, 5, closed_at=datetime(2026, 1, 1, tzinfo=UTC)
        )


def test_frontier_can_close_after_all_pages_finish(frontier: CrawlFrontier) -> None:
    closed = frontier.complete_page().close(datetime(2026, 1, 1, tzinfo=UTC))

    assert closed.closed_at == datetime(2026, 1, 1, tzinfo=UTC)


def test_admit_adds_outstanding_work(frontier: CrawlFrontier) -> None:
    admitted = frontier.admit(2)

    assert admitted.admitted_pages == 3
    assert admitted.outstanding_pages == 3


def test_admit_rejects_capacity_overflow(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError, match="frontier page limit exceeded"):
        frontier.admit(5)


def test_admit_rejects_nonpositive_count(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError, match="admitted page count must be positive"):
        frontier.admit(0)


def test_complete_page_accounts_for_success(frontier: CrawlFrontier) -> None:
    completed = frontier.complete_page()

    assert completed.outstanding_pages == 0
    assert completed.completed_pages == 1


def test_fail_page_accounts_for_failure(frontier: CrawlFrontier) -> None:
    failed = frontier.fail_page()

    assert failed.outstanding_pages == 0
    assert failed.failed_pages == 1


def test_complete_rejects_no_outstanding_pages(frontier: CrawlFrontier) -> None:
    completed = frontier.complete_page()

    with pytest.raises(ValueError, match="frontier has no outstanding pages"):
        completed.complete_page()


def test_close_rejects_outstanding_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError, match="a closed frontier cannot have outstanding pages"):
        frontier.close(datetime(2026, 1, 1, tzinfo=UTC))


def test_closed_frontier_rejects_admission(frontier: CrawlFrontier) -> None:
    closed = frontier.complete_page().close(datetime(2026, 1, 1, tzinfo=UTC))

    with pytest.raises(ValueError, match="frontier is closed"):
        closed.admit()
