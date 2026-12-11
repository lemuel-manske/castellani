from typing import Any, ClassVar, Protocol
from dataclasses import Field

from utils.types import JSON


class Dataclass(Protocol):
    __dataclass_fields__: ClassVar[dict[str, Field[Any]]]


def asjson(data: Dataclass | dict[str, Any]) -> JSON:
    """
    Convert a dataclass or dictionary to a JSON-serializable
    dictionary with camelCase keys.
    """

    def snake_to_camel(s: str) -> str:
        parts = s.split('_')

        return parts[0] + ''.join(p.title() for p in parts[1:])

    if isinstance(data, dict):
        return {
            snake_to_camel(k): v
            for k, v in data.items()
        }

    return {
        snake_to_camel(field): getattr(data, field)
        for field in data.__dataclass_fields__
    }
