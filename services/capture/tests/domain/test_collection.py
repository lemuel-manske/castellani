import pytest

from domain.capture import Collection


def test_collection_id_is_its_origin() -> None:
    collection = Collection("https://example.org")

    assert collection.id == "https://example.org"


def test_collection_rejects_address_with_path() -> None:
    with pytest.raises(ValueError, match="collection origin must be a normalized origin"):
        Collection("https://example.org/page")


def test_collection_rejects_unnormalized_origin() -> None:
    with pytest.raises(ValueError, match="collection origin must be a normalized origin"):
        Collection("https://EXAMPLE.org")
