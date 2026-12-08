from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..roles import Entity
from .crawl import CrawlScope
from .frontier import ArchiveRunID
from .page import PageID
from .url import URL, InvalidURL

if TYPE_CHECKING:
    from .discovery import DiscoveredPage

type TaskID = str


@dataclass(frozen=True)
class Task(Entity):
    id: TaskID

    page_id: PageID
    archive_run_id: ArchiveRunID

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

            discovered.setdefault(url, DiscoveredPage(id=url, depth=depth))

        return tuple(discovered.values())
