from adapters.persistence.dynamodb.values import deserialize_attribute


def test_deserialize_attribute_reads_a_string_set() -> None:
    assert deserialize_attribute({"SS": ["https://example.org"]}) == {
        "https://example.org"
    }
