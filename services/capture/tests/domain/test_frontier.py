from dataclasses import replace
from datetime import UTC, datetime

import pytest

from domain.capture import CrawlFrontier, CrawlScope


@pytest.fixture
def frontier(scope: CrawlScope) -> CrawlFrontier:
    return CrawlFrontier("frontier-1", "archive-1", scope, max_depth=2, max_pages=5)


def test_frontier_rejects_negative_max_depth(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, max_depth=-1, max_pages=1)


def test_frontier_rejects_zero_max_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, max_depth=0, max_pages=0)


def test_frontier_rejects_negative_admitted_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, admitted_pages=-1)


def test_frontier_rejects_negative_outstanding_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, outstanding_pages=-1)


def test_frontier_rejects_negative_completed_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, completed_pages=-1)


def test_frontier_rejects_negative_failed_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, failed_pages=-1)


def test_frontier_requires_accounted_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, admitted_pages=2)


def test_frontier_rejects_exceeding_capacity(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, admitted_pages=6, outstanding_pages=6)


def test_frontier_cannot_close_with_outstanding_pages(frontier: CrawlFrontier) -> None:
    with pytest.raises(ValueError):
        replace(frontier, closed_at=datetime(2026, 1, 1, tzinfo=UTC))


def test_frontier_can_close_after_all_pages_finish(frontier: CrawlFrontier) -> None:
    closed = replace(frontier, outstanding_pages=0, completed_pages=1, closed_at=datetime.now(UTC))

    assert closed.closed_at is not None
