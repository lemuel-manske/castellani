from dataclasses import dataclass

from ..roles import Entity
from .url import Address

type CollectionID = str


@dataclass(frozen=True)
class Collection(Entity):
    origin: str

    def __post_init__(self) -> None:
        address = Address.of(self.origin)

        if address.origin() != self.origin or address.navigation_url != f"{self.origin}/":
            raise ValueError("collection origin must be a normalized origin")

    @property
    def id(self) -> CollectionID:
        return self.origin
