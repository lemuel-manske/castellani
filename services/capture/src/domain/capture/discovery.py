from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..roles import DomainService, ValueObject
from .archive import ArchiveID
from .crawl import CrawlScope
from .discovered_page import DiscoveredPage
from .task import Task, discover_pages
from .url import URL

MAX_NEW_PAGES_PER_BATCH = 30
MAX_DEPTH_UPDATES_PER_BATCH = 18


@dataclass(frozen=True)
class DiscoveryPlan(ValueObject):
    new_pages: tuple[DiscoveredPage, ...]
    depth_updates: Mapping[URL, int]


class DiscoveryStore(ABC):
    @abstractmethod
    def find(self, archive_id: ArchiveID, url: URL) -> DiscoveredPage | None: ...


class DiscoveryPlanner(DomainService):
    def __init__(self, pages: DiscoveryStore) -> None:
        self.pages = pages

    def plan(
        self,
        parent: Task,
        scope: CrawlScope,
        discovered: tuple[DiscoveredPage, ...],
        max_depth: int,
        admitted: int,
        maximum: int,
        max_new_pages: int = MAX_NEW_PAGES_PER_BATCH,
        max_depth_updates: int = MAX_DEPTH_UPDATES_PER_BATCH,
    ) -> DiscoveryPlan:
        queue = deque(discovered)

        remaining = max(0, maximum - admitted)

        depth_updates: dict[URL, int] = {}
        new_pages: dict[URL, DiscoveredPage] = {}
        seen: dict[URL, int] = {}

        while queue:
            page = queue.popleft()

            url = page.url_key

            if url == parent.page_id:
                continue

            previous_depth = seen.get(url)

            if previous_depth is not None and page.depth >= previous_depth:
                continue

            seen[url] = page.depth

            if url in new_pages:
                new_pages[url] = replace(new_pages[url], depth=page.depth)

                continue

            existing = self.pages.find(parent.archive_id, url)

            if existing is None:
                if len(new_pages) < remaining and len(new_pages) < max_new_pages:
                    new_pages[url] = page

                continue

            if existing.address.navigation_url != page.address.navigation_url:
                raise RuntimeError(
                    "URL identity hash collision: stored navigation identity differs"
                )

            if existing.depth <= page.depth:
                continue

            if url not in depth_updates and len(depth_updates) >= max_depth_updates:
                continue

            depth_updates[url] = min(depth_updates.get(url, page.depth), page.depth)

            queue.extend(
                discover_pages(
                    existing.outgoing_links,
                    scope,
                    page.depth,
                    max_depth,
                )
            )

        urls = tuple(new_pages.values())

        return DiscoveryPlan(urls, depth_updates)
