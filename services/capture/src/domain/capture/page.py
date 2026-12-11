from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Entity
from .archive_id import ArchiveID
from .url import Address

type CollectionID = str
type PageID = str


@dataclass(frozen=True)
class Page(Entity):
    id_: PageID

    collection_id: CollectionID

    address: Address


class PageStore(ABC):
    @abstractmethod
    async def get_all(
        self,
        archive_id: ArchiveID,
        limit: int,
        cursor: str | None,
    ) -> list[Page]: ...
