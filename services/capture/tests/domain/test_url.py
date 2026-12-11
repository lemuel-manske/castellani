import pytest

from domain.capture import URL, Address, InvalidURL


def test_identity_normalizes_scheme_host_default_port_and_dot_segments() -> None:
    identity = Address.of("HTTPS://EXAMPLE.COM:443/a/../Course/%7euser?q=2&q=1#section")

    assert identity.fetch_url == "https://example.com/Course/~user?q=2&q=1"
    assert identity.navigation_url == identity.fetch_url
    assert identity.discovery_url.endswith("#section")


def test_identity_preserves_path_case_trailing_slash_and_query_order() -> None:
    course = URL.of("https://example.com/Course?a=1&b=2")
    lowercase = URL.of("https://example.com/course?a=1&b=2")
    trailing_slash = URL.of("https://example.com/Course/?a=1&b=2")
    reordered_query = URL.of("https://example.com/Course?b=2&a=1")

    assert len({course.key, lowercase.key, trailing_slash.key}) == 3
    assert course.key != reordered_query.key


def test_identity_ignores_ordinary_fragments() -> None:
    first = Address.of("https://example.com/article#introduction")
    second = Address.of("https://example.com/article#conclusion")

    assert first.fetch_url == second.fetch_url
    assert first.navigation_url == second.navigation_url
    assert first.url == second.url


def test_identity_preserves_hash_routes_as_distinct_navigation_targets() -> None:
    settings = Address.of("https://example.com/#/settings")
    dashboard = Address.of("https://example.com/#/dashboard")
    nested = Address.of("https://example.com/app#!/dashboard")

    assert settings.fetch_url == dashboard.fetch_url
    assert settings.navigation_url.endswith("#/settings")
    assert dashboard.navigation_url.endswith("#/dashboard")
    assert settings.url != dashboard.url
    assert nested.navigation_url.endswith("#!/dashboard")


def test_identity_normalizes_unreserved_but_not_reserved_percent_escapes() -> None:
    escaped = Address.of("https://example.com/a%7eb%2fc")
    literal = Address.of("https://example.com/a~b%2Fc")

    assert escaped.fetch_url == "https://example.com/a~b%2Fc"
    assert escaped.url == literal.url


def test_identity_preserves_repeated_path_slashes() -> None:
    identity = Address.of("https://example.com/a//b")

    assert identity.fetch_url == "https://example.com/a//b"


def test_origin_uses_the_normalized_scheme_and_authority() -> None:
    url = Address.of("HTTPS://EXAMPLE.COM:443/a")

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


def test_existing_identity_key_can_be_reconstructed() -> None:
    original = URL.of("https://example.com/page")

    assert URL(original.key) == original


def test_address_exposes_its_identity() -> None:
    address = Address.of("https://example.com/page")

    assert address.url == URL.of("https://example.com/page")
