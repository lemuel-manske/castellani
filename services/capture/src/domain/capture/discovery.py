from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..roles import DomainService, ValueObject
from .crawl import CrawlScope, DiscoveredPage
from .task import PageTask

MAX_NEW_PAGES_PER_BATCH = 30
MAX_DEPTH_UPDATES_PER_BATCH = 18


@dataclass(frozen=True)
class DiscoveryPlan(ValueObject):
    new_pages: tuple[DiscoveredPage, ...]
    depth_updates: Mapping[str, int]


class DiscoveryStore(ABC):
    @abstractmethod
    def find(self, archive_id: str, url_key: str) -> DiscoveredPage | None: ...


class DiscoveryPlanner(DomainService):
    def __init__(self, pages: DiscoveryStore) -> None:
        self.pages = pages

    def plan(
        self,
        parent: PageTask,
        discovered: tuple[DiscoveredPage, ...],
        scope: CrawlScope,
        max_depth: int,
        admitted: int,
        maximum: int,
        max_new_pages: int = MAX_NEW_PAGES_PER_BATCH,
        max_depth_updates: int = MAX_DEPTH_UPDATES_PER_BATCH,
    ) -> DiscoveryPlan:
        queue = deque(discovered)
        new_pages: dict[str, DiscoveredPage] = {}
        depth_updates: dict[str, int] = {}
        seen: dict[str, int] = {}
        remaining = max(0, maximum - admitted)

        while queue:
            page = queue.popleft()
            url_key = page.identity.cannon_url

            if url_key == parent.url_key:
                continue

            previous_depth = seen.get(url_key)

            if previous_depth is not None and page.depth >= previous_depth:
                continue

            seen[url_key] = page.depth

            if url_key in new_pages:
                new_pages[url_key] = replace(new_pages[url_key], depth=page.depth)

                continue

            existing = self.pages.find(parent.archive_id, url_key)

            if existing is None:
                if len(new_pages) < remaining and len(new_pages) < max_new_pages:
                    new_pages[url_key] = page

                continue

            if existing.identity.navigation_url != page.identity.navigation_url:
                raise RuntimeError(
                    "URL identity hash collision: stored navigation identity differs"
                )

            if existing.depth <= page.depth:
                continue

            if url_key not in depth_updates and len(depth_updates) >= max_depth_updates:
                continue

            depth_updates[url_key] = min(depth_updates.get(url_key, page.depth), page.depth)
            task = PageTask(parent.archive_id, url_key, page.identity.navigation_url, page.depth)
            queue.extend(task.discover(existing.outgoing_links, scope, max_depth))

        return DiscoveryPlan(tuple(new_pages.values()), depth_updates)
