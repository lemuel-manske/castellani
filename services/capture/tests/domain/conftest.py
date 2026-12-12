from datetime import UTC, datetime

import pytest
from support.domain import FakePageStore, FakeTaskStore

from domain.capture import (
    URL,
    Address,
    CaptureClaim,
    CrawlFrontier,
    CrawlScope,
    DiscoveryPlanner,
    Page,
    Snapshot,
    Task,
)


@pytest.fixture
def scope() -> CrawlScope:
    return CrawlScope.from_seed("https://example.org/", allowed_origins=("https://other.example/",))


@pytest.fixture
def page_store() -> FakePageStore:
    return FakePageStore()


@pytest.fixture
def task_store() -> FakeTaskStore:
    return FakeTaskStore()


@pytest.fixture
def discovery_planner(
    page_store: FakePageStore,
    task_store: FakeTaskStore,
) -> DiscoveryPlanner:
    return DiscoveryPlanner(page_store, task_store)


@pytest.fixture
def discovered_page() -> Page:
    return Page(Address.of("https://example.org/a"))


@pytest.fixture
def frontier(scope: CrawlScope) -> CrawlFrontier:
    return CrawlFrontier("frontier-1", "archive-1", scope=scope, max_depth=2, max_pages=5)


@pytest.fixture
def task() -> Task:
    return Task(
        archive_id="archive-1",
        page_id=URL.of("https://example.org/"),
        depth=0,
    )


@pytest.fixture
def capture_claim(task: Task) -> CaptureClaim:
    return CaptureClaim(
        archive_id=task.archive_id,
        page_id=task.page_id,
        attempt_id="attempt",
        fence=1,
        lease_until=100,
    )


@pytest.fixture
def snapshot(task: Task) -> Snapshot:
    return Snapshot(
        id_="snapshot-1",
        page_id=task.page_id,
        archive_id=task.archive_id,
        attempt_id="attempt",
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        address=Address.of("https://example.org/"),
        warc_artifact_ids=("warc-1",),
    )
