from dataclasses import dataclass

from ..roles import ValueObject
from .url import URL, Address


@dataclass(frozen=True)
class DiscoveredPage(ValueObject):
    """A normalized navigational page discovered one hop from a parent task."""

    address: Address

    depth: int

    outgoing_links: tuple[str, ...] = ()

    @property
    def url_key(self) -> URL:
        return self.address.url

    def __post_init__(self) -> None:
        if self.depth < 0:
            raise ValueError("depth must not be negative")
