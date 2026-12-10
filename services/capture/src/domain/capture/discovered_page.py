from dataclasses import dataclass

from ..roles import ValueObject
from .url import URL


@dataclass(frozen=True)
class DiscoveredPage(ValueObject):
    """A normalized navigational page discovered one hop from a parent task."""

    id_: URL

    depth: int

    outgoing_links: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.depth < 0:
            raise ValueError("depth must not be negative")
