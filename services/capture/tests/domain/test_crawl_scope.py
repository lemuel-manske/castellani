import pytest

from domain.capture import CrawlScope, OutOfScopeRedirect, PageTask


def test_scope_filters_invalid_and_out_of_scope_links_without_normalizing_them() -> None:
    scope = CrawlScope.from_seed("https://example.org/")

    assert scope.filter_links(
        (
            "mailto:person@example.org",
            "https://example.org:invalid/path",
            "https://elsewhere.test/",
            "https://EXAMPLE.org:443/a/../b",
            "https://example.org/b#section",
            "https://EXAMPLE.org:443/a/../b",
        )
    ) == ("https://EXAMPLE.org:443/a/../b", "https://example.org/b#section")


def test_discover_keeps_valid_in_scope_urls() -> None:
    scope = CrawlScope.from_seed("https://example.org/", ("https://other.example/",))
    parent = PageTask("archive-1", "parent", "https://example.org/", 0)

    discovered = parent.discover(
        (
            "mailto:person@example.org",
            "https://example.org:invalid/path",
            "https://elsewhere.test/",
            "https://example.org/a",
            "https://other.example/b",
        ),
        scope,
    )

    assert [page.identity.navigation_url for page in discovered] == [
        "https://example.org/a",
        "https://other.example/b",
    ]


def test_discover_preserves_order_and_removes_duplicates() -> None:
    scope = CrawlScope.from_seed("https://example.org/")
    parent = PageTask("archive-1", "parent", "https://example.org/", 0)

    discovered = parent.discover(
        ("https://example.org/b", "https://example.org/a", "https://example.org/b"),
        scope,
    )

    assert [page.identity.navigation_url for page in discovered] == [
        "https://example.org/b",
        "https://example.org/a",
    ]


def test_discover_preserves_original_discovery_urls() -> None:
    scope = CrawlScope.from_seed("https://example.org/")
    parent = PageTask("archive-1", "parent", "https://example.org/", 0)

    discovered = parent.discover(
        ("https://EXAMPLE.org:443/a/../b", "https://example.org/b#/dashboard"),
        scope,
    )

    assert [page.identity.discovery_url for page in discovered] == [
        "https://EXAMPLE.org:443/a/../b",
        "https://example.org/b#/dashboard",
    ]


@pytest.mark.parametrize(
    ("final_url", "redirect_chain"),
    (
        (None, ()),
        ("https://example.org/final", ()),
        (None, ("https://example.org/redirect",)),
        ("https://other.example/final", ("https://example.org/redirect",)),
    ),
)
def test_validate_navigation_accepts_in_scope_urls(
    final_url: str | None, redirect_chain: tuple[str, ...]
) -> None:
    scope = CrawlScope.from_seed("https://example.org/", ("https://other.example/",))

    assert scope.validate_navigation(final_url, redirect_chain) is None


@pytest.mark.parametrize(
    ("final_url", "redirect_chain"),
    (
        ("https://elsewhere.test/final", ()),
        ("https://example.org/final", ("https://elsewhere.test/redirect",)),
        (None, ("https://elsewhere.test/redirect",)),
        ("invalid URL", ()),
    ),
)
def test_validate_navigation_rejects_out_of_scope_urls(
    final_url: str | None, redirect_chain: tuple[str, ...]
) -> None:
    scope = CrawlScope.from_seed("https://example.org/")

    with pytest.raises(OutOfScopeRedirect):
        scope.validate_navigation(final_url, redirect_chain)
