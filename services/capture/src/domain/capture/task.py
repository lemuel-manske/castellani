from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Entity
from .archive import ArchiveID
from .crawl import CrawlScope
from .discovery import DiscoveredPage
from .page import PageID
from .url import URL, InvalidURL

type TaskID = str


@dataclass(frozen=True)
class Task(Entity):
    id: TaskID

    page_id: PageID
    archive_id: ArchiveID

    url: URL
    depth: int

    def discover(
        self,
        outgoing: tuple[str, ...],
        scope: CrawlScope,
        max_depth: int,
    ) -> tuple[DiscoveredPage, ...]:
        from .discovery import DiscoveredPage

        depth = self.depth + 1

        if depth > max_depth:
            return ()

        discovered: dict[URL, DiscoveredPage] = {}

        for link in outgoing:
            if not scope.contains(link):
                continue

            try:
                url = URL.of(link)
            except InvalidURL:
                continue

            discovered.setdefault(url, DiscoveredPage(id_=url, depth=depth))

        return tuple(discovered.values())


class TaskStore(ABC):
    @abstractmethod
    async def fail_pending(
        self, archive_id: ArchiveID, url: URL, reason_code: str, message: str
    ) -> None: ...
