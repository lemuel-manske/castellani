from domain.capture import URL, Address, Page


def test_page_id_is_derived_from_its_address() -> None:
    page = Page(Address.of("https://EXAMPLE.org:443/a"))

    assert page.id == URL.of("https://example.org/a")


def test_page_collection_is_its_origin() -> None:
    page = Page(Address.of("https://example.org:8443/a"))

    assert page.collection_id == "https://example.org:8443"
