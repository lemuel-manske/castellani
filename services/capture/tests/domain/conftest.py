from datetime import UTC, datetime

import pytest

from domain.capture import URL, Address, CaptureClaim, CrawlScope, Snapshot, Task


@pytest.fixture
def scope() -> CrawlScope:
    return CrawlScope.from_seed("https://example.org/", allowed_origins=("https://other.example/",))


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
        capture_attempt_id="attempt",
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        address=Address.of("https://example.org/"),
        warc_artifact_ids=("warc-1",),
    )
