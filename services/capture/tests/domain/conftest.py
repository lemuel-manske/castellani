import pytest

from domain.capture import URL, CaptureAttempt, CaptureClaim, CrawlScope, Task


@pytest.fixture
def scope() -> CrawlScope:
    return CrawlScope.from_seed("https://example.org/", allowed_origins=("https://other.example/",))


@pytest.fixture
def task() -> Task:
    return Task(
        id="task-1",
        page_id="page-1",
        archive_id="archive-1",
        url=URL.of("https://example.org/"),
        depth=0,
    )


@pytest.fixture
def capture_claim(task: Task) -> CaptureClaim:
    return CaptureClaim(
        task,
        lease_until=100,
        attempt=CaptureAttempt(
            "attempt",
            fence=1,
            task_id=task.id,
        ),
    )
