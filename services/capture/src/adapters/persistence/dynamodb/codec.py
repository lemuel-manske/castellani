from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, cast

from boto3.dynamodb.types import TypeDeserializer

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.type_defs import AttributeValueTypeDef

type DynamoDBItem = Mapping[str, Any]


def encode_item(value: Mapping[str, object]) -> dict[str, Any]:
    return {key: encode_attribute(item) for key, item in value.items()}


def encode_attribute(value: object) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"BOOL": value}

    if isinstance(value, str):
        return {"S": value}

    if isinstance(value, int):
        return {"N": str(value)}

    if isinstance(value, dict):
        return {"M": encode_item(cast(dict[str, object], value))}

    if isinstance(value, list):
        return {"L": [encode_attribute(item) for item in cast(list[object], value)]}

    raise TypeError(f"unsupported DynamoDB message value: {type(value).__name__}")


def decode_item(item: DynamoDBItem) -> dict[str, object]:
    deserializer = TypeDeserializer()
    values: dict[str, object] = {}

    for name, value in item.items():
        if not isinstance(value, dict):
            raise RuntimeError(f"DynamoDB record has an invalid {name} attribute")

        attribute = cast("AttributeValueTypeDef", value)

        if len(attribute) != 1:
            raise RuntimeError(f"DynamoDB record has an invalid {name} attribute")

        try:
            values[name] = deserializer.deserialize(attribute)
        except (
            TypeError,
            ValueError,
            ArithmeticError,
            AttributeError,
            KeyError,
            IndexError,
        ) as error:
            raise RuntimeError(f"DynamoDB record has an invalid {name} attribute") from error

    return values
