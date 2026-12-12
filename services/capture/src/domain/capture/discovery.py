from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass

from ..roles import DomainService, ValueObject
from .crawl import CrawlScope
from .page import Page, PageID, PageStore
from .task import Task, TaskStore, discover_pages

MAX_NEW_PAGES_PER_BATCH = 30
MAX_DEPTH_UPDATES_PER_BATCH = 18


@dataclass(frozen=True)
class DiscoveryPlan(ValueObject):
    new_pages: tuple[Page, ...]
    new_tasks: tuple[Task, ...]
    depth_updates: Mapping[PageID, int]


class DiscoveryPlanner(DomainService):
    def __init__(self, pages: PageStore, tasks: TaskStore) -> None:
        self.pages = pages
        self.tasks = tasks

    async def plan(
        self,
        parent: Task,
        scope: CrawlScope,
        discovered: tuple[Page, ...],
        max_depth: int,
        admitted: int,
        maximum: int,
        max_new_pages: int = MAX_NEW_PAGES_PER_BATCH,
        max_depth_updates: int = MAX_DEPTH_UPDATES_PER_BATCH,
    ) -> DiscoveryPlan:
        queue = deque((page, parent.depth + 1) for page in discovered)

        remaining = max(0, maximum - admitted)

        depth_updates: dict[PageID, int] = {}
        new_pages: dict[PageID, Page] = {}
        new_tasks: dict[PageID, Task] = {}
        seen: dict[PageID, int] = {}

        while queue:
            page, depth = queue.popleft()

            page_id = page.id

            if (
                page_id == parent.page_id
                or depth > max_depth
                or not scope.contains(page.address.navigation_url)
            ):
                continue

            previous_depth = seen.get(page_id)

            if previous_depth is not None and depth >= previous_depth:
                continue

            seen[page_id] = depth

            if page_id in new_tasks:
                new_tasks[page_id] = new_tasks[page_id].update_depth(depth)

                continue

            existing_page = await self.pages.find(page_id)

            if (
                existing_page is not None
                and existing_page.address.navigation_url != page.address.navigation_url
            ):
                raise RuntimeError(
                    "URL identity hash collision: stored navigation identity differs"
                )

            existing = await self.tasks.find(parent.archive_id, page_id)

            if existing is None:
                if len(new_tasks) < remaining and len(new_tasks) < max_new_pages:
                    if existing_page is None:
                        new_pages[page_id] = page

                    new_tasks[page_id] = Task(
                        archive_id=parent.archive_id, page_id=page_id, depth=depth
                    )

                continue

            if existing_page is None:
                raise RuntimeError("existing task references a missing page")

            if existing.depth <= depth:
                continue

            if page_id not in depth_updates and len(depth_updates) >= max_depth_updates:
                continue

            depth_updates[page_id] = min(depth_updates.get(page_id, depth), depth)
            capture = await self.tasks.find_capture(parent.archive_id, page_id)

            if capture is not None:
                children = discover_pages(
                    capture.outgoing_links, scope, depth, max_depth
                )
                queue.extend((child, depth + 1) for child in children)

        return DiscoveryPlan(tuple(new_pages.values()), tuple(new_tasks.values()), depth_updates)
