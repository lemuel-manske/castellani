from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Entity
from .archive_id import ArchiveID
from .collection import CollectionID
from .url import URL, Address

type PageID = URL


def page_id_from_key(key: str) -> PageID:
    return URL(key)


@dataclass(frozen=True)
class Page(Entity):
    address: Address

    @property
    def id(self) -> PageID:
        return self.address.url

    @property
    def collection_id(self) -> CollectionID:
        return self.address.origin()


@dataclass(frozen=True)
class PageBatch:
    pages: tuple[Page, ...]
    next_cursor: str | None = None


class PageStore(ABC):
    @abstractmethod
    async def find(self, page_id: PageID) -> Page | None: ...

    @abstractmethod
    async def get_all(
        self,
        archive_id: ArchiveID,
        limit: int,
        cursor: str | None,
    ) -> PageBatch: ...
