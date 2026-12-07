from dataclasses import replace

import pytest
import time

from domain.capture.crawl import (
    MANIFEST_PENDING,
    ClosedCrawl,
    Crawl,
    DiscoveredPage,
    StartedCrawl,
)
from domain.capture.url import URL

STARTED_AT = 1781006400
CLOSED_AT = 1781006460

@pytest.fixture
def started() -> StartedCrawl:
    crawl = Crawl(
        archive_id="archive-1",
        seed_url="https://example.org/",
        max_depth=2,
        max_pages=10,
        allowed_origins=("https://other.example/",),
        collection_id="collection-1",
        normalizer_version="v1",
    )

    return crawl.start(STARTED_AT)


def test_start_admits_the_seed_as_outstanding_work(started: StartedCrawl) -> None:
    assert (
        started.admitted_pages,
        started.outstanding_pages,
        started.completed_pages,
        started.failed_pages,
        started.created_at,
    ) == (1, 1, 0, 0, STARTED_AT)


def test_started_crawl_preserves_its_scope(started: StartedCrawl) -> None:
    assert started.scope.origins == frozenset(("https://example.org", "https://other.example"))


def test_admission_accounts_for_new_pages_as_outstanding_work(started: StartedCrawl) -> None:
    pages = (
        DiscoveredPage(URL.of("https://example.org/a"), 1),
        DiscoveredPage(URL.of("https://example.org/b"), 1),
    )

    assert started.admit(pages) == replace(started, admitted_pages=3, outstanding_pages=3)


def test_admission_can_fill_the_remaining_capacity(started: StartedCrawl) -> None:
    started = replace(started, max_pages=2)
    pages = (DiscoveredPage(URL.of("https://example.org/a"), 1),)

    assert started.admit(pages) == replace(started, admitted_pages=2, outstanding_pages=2)


def test_admission_rejects_a_plan_exceeding_remaining_capacity(started: StartedCrawl) -> None:
    started = replace(started, max_pages=1)
    pages = (DiscoveredPage(URL.of("https://example.org/a"), 1),)

    with pytest.raises(ValueError, match="crawl page quota exceeded"):
        started.admit(pages)


def test_no_new_pages_leave_counters_unchanged_even_when_quota_is_full(
    started: StartedCrawl,
) -> None:
    started = replace(started, max_pages=1)

    assert started.admit(()) is started


def test_admission_preserves_previous_task_outcomes(started: StartedCrawl) -> None:
    started = replace(
        started,
        admitted_pages=3,
        outstanding_pages=1,
        completed_pages=1,
        failed_pages=1,
    )
    pages = (DiscoveredPage(URL.of("https://example.org/a"), 1),)

    assert started.admit(pages) == replace(started, admitted_pages=4, outstanding_pages=2)


def test_completing_a_task_keeps_a_crawl_with_more_work_started(started: StartedCrawl) -> None:
    started = replace(started, admitted_pages=3, outstanding_pages=3)

    assert started.page_completed(CLOSED_AT) == replace(
        started, outstanding_pages=2, completed_pages=1
    )


def test_failing_a_task_keeps_a_crawl_with_more_work_started(started: StartedCrawl) -> None:
    started = replace(started, admitted_pages=3, outstanding_pages=3)

    assert started.page_failed(CLOSED_AT) == replace(started, outstanding_pages=2, failed_pages=1)


def test_completing_the_seed_closes_admission_and_schedules_a_manifest(
    started: StartedCrawl,
) -> None:
    closed = started.page_completed(CLOSED_AT)

    assert closed == ClosedCrawl(
        archive_id=started.archive_id,
        seed_url=started.seed_url,
        max_depth=started.max_depth,
        max_pages=started.max_pages,
        admitted_pages=1,
        completed_pages=1,
        failed_pages=0,
        created_at=STARTED_AT,
        closed_at=CLOSED_AT,
        allowed_origins=started.allowed_origins,
        collection_id=started.collection_id,
        normalizer_version=started.normalizer_version,
    )


def test_failed_seed_also_produces_a_pending_manifest(started: StartedCrawl) -> None:
    closed = started.page_failed(CLOSED_AT)
    assert isinstance(closed, ClosedCrawl)

    assert (
        closed.completed_pages,
        closed.failed_pages,
        closed.outstanding_pages,
        closed.manifest_status,
    ) == (0, 1, 0, MANIFEST_PENDING)


def test_mixed_task_outcomes_close_only_when_all_work_is_accounted_for(
    started: StartedCrawl,
) -> None:
    started = replace(started, admitted_pages=3, outstanding_pages=3)
    completed = started.page_completed(STARTED_AT)
    assert isinstance(completed, StartedCrawl)

    failed = completed.page_failed(STARTED_AT)
    assert isinstance(failed, StartedCrawl)

    closed = failed.page_completed(CLOSED_AT)
    assert isinstance(closed, ClosedCrawl)

    assert (
        closed.admitted_pages,
        closed.outstanding_pages,
        closed.completed_pages,
        closed.failed_pages,
        closed.closed_at,
    ) == (3, 0, 2, 1, CLOSED_AT)


@pytest.mark.parametrize(
    "changes",
    (
        {"outstanding_pages": 0},
        {"completed_pages": -1, "outstanding_pages": 2},
        {"failed_pages": -1, "outstanding_pages": 2},
        {"admitted_pages": 2},
        {"max_pages": 0},
        {"max_depth": -1},
        {"admitted_pages": 11, "outstanding_pages": 11},
    ),
)
def test_started_crawl_rejects_invalid_accounting(
    started: StartedCrawl, changes: dict[str, int]
) -> None:
    with pytest.raises(ValueError):
        replace(started, **changes)


def test_closing_a_crawl_does_not_mutate_the_preceding_state(started: StartedCrawl) -> None:
    started.page_completed(CLOSED_AT)

    assert (
        started.outstanding_pages,
        started.completed_pages,
        started.failed_pages,
    ) == (1, 0, 0)
