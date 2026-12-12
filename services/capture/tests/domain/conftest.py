import pytest

from domain.capture import Address, CaptureClaim, CrawlScope, Task


@pytest.fixture
def scope() -> CrawlScope:
    return CrawlScope.from_seed("https://example.org/", allowed_origins=("https://other.example/",))


@pytest.fixture
def task() -> Task:
    return Task(
        id="task-1",
        page_id="page-1",
        archive_id="archive-1",
        address=Address.of("https://example.org/"),
        depth=0,
    )


@pytest.fixture
def capture_claim(task: Task) -> CaptureClaim:
    return CaptureClaim(
        archive_id=task.archive_id,
        task_id=task.id,
        attempt_id="attempt",
        fence=1,
        lease_until=100,
    )
