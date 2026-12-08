import pytest

from domain.capture import URL, InvalidURL


def test_identity_normalizes_scheme_host_default_port_and_dot_segments() -> None:
    identity = URL.of("HTTPS://EXAMPLE.COM:443/a/../Course/%7euser?q=2&q=1#section")

    assert identity.fetch_url == "https://example.com/Course/~user?q=2&q=1"
    assert identity.navigation_url == identity.fetch_url
    assert identity.discovery_url.endswith("#section")


def test_identity_preserves_path_case_trailing_slash_and_query_order() -> None:
    course = URL.of("https://example.com/Course?a=1&b=2")
    lowercase = URL.of("https://example.com/course?a=1&b=2")
    trailing_slash = URL.of("https://example.com/Course/?a=1&b=2")
    reordered_query = URL.of("https://example.com/Course?b=2&a=1")

    assert len({course.cannon_url, lowercase.cannon_url, trailing_slash.cannon_url}) == 3
    assert course.cannon_url != reordered_query.cannon_url


def test_identity_ignores_ordinary_fragments() -> None:
    first = URL.of("https://example.com/article#introduction")
    second = URL.of("https://example.com/article#conclusion")

    assert first.fetch_url == second.fetch_url
    assert first.navigation_url == second.navigation_url
    assert first.cannon_url == second.cannon_url


def test_identity_preserves_hash_routes_as_distinct_navigation_targets() -> None:
    settings = URL.of("https://example.com/#/settings")
    dashboard = URL.of("https://example.com/#/dashboard")
    nested = URL.of("https://example.com/app#!/dashboard")

    assert settings.fetch_url == dashboard.fetch_url
    assert settings.navigation_url.endswith("#/settings")
    assert dashboard.navigation_url.endswith("#/dashboard")
    assert settings.cannon_url != dashboard.cannon_url
    assert nested.navigation_url.endswith("#!/dashboard")


def test_identity_normalizes_unreserved_but_not_reserved_percent_escapes() -> None:
    escaped = URL.of("https://example.com/a%7eb%2fc")
    literal = URL.of("https://example.com/a~b%2Fc")

    assert escaped.fetch_url == "https://example.com/a~b%2Fc"
    assert escaped.cannon_url == literal.cannon_url


def test_identity_preserves_repeated_path_slashes() -> None:
    identity = URL.of("https://example.com/a//b")

    assert identity.fetch_url == "https://example.com/a//b"


def test_origin_uses_the_normalized_scheme_and_authority() -> None:
    url = URL.of("HTTPS://EXAMPLE.COM:443/a")

    assert url.origin() == "https://example.com"


@pytest.mark.parametrize(
    "url",
    (
        "",
        "ftp://example.com/file",
        "https://user:password@example.com/",
        "https://example.com:70000/",
        "https://example.com:0/",
        "/relative/path",
    ),
)
def test_identity_rejects_invalid_navigation_urls(url: str) -> None:
    with pytest.raises(InvalidURL):
        URL.of(url)
