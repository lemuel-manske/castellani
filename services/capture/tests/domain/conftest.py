import pytest

from domain.capture import URL, CrawlScope, Task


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
