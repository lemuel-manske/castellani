from dataclasses import dataclass

from ..roles import Entity
from .url import URL

type CollectionID = str
type PageID = str


@dataclass(frozen=True)
class Page(Entity):
    id_: PageID

    collection_id: CollectionID

    url: URL
