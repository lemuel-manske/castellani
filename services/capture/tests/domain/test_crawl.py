import pytest

from domain.capture import Address, CrawlScope, Page, Task


@pytest.mark.parametrize("url", ["https://example.org/page", "https://other.example/path"])
def test_scope_accepts_allowed_origins(scope: CrawlScope, url: str) -> None:
    assert scope.contains(url)


@pytest.mark.parametrize("url", ["https://elsewhere.example/", "not a url", "http://example.org/"])
def test_scope_rejects_other_origins_and_invalid_urls(scope: CrawlScope, url: str) -> None:
    assert not scope.contains(url)


def test_discovery_returns_page(task: Task, scope: CrawlScope) -> None:
    pages = task.discover(("https://example.org/page",), scope, max_depth=1)

    assert pages[0] == Page(Address.of("https://example.org/page"))


def test_discovery_respects_maximum_depth(task: Task, scope: CrawlScope) -> None:
    assert task.discover(("https://example.org/page",), scope, max_depth=0) == ()


def test_discovery_filters_invalid_and_out_of_scope_urls(task: Task, scope: CrawlScope) -> None:
    assert task.discover(("invalid", "https://outside.example/"), scope, max_depth=1) == ()


def test_discovery_deduplicates_url_identity(task: Task, scope: CrawlScope) -> None:
    pages = task.discover(
        ("https://example.org/a#one", "https://example.org/a#two"), scope, max_depth=1
    )

    assert len(pages) == 1


def test_scope_normalizes_origins() -> None:
    scope = CrawlScope.from_seed("https://EXAMPLE.org:443/path")

    assert scope.contains("https://example.org/other")
