from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

from ..roles import Entity
from .archive_id import ArchiveID
from .crawl import CrawlScope
from .discovered_page import DiscoveredPage
from .page import PageID
from .task_id import TaskID
from .url import URL, Address, InvalidURL

type TaskStatus = Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]


@dataclass(frozen=True)
class Task(Entity):
    id: TaskID

    page_id: PageID
    archive_id: ArchiveID

    url: URL

    depth: int

    status: TaskStatus = "PENDING"
    error_code: str | None = None

    def discover(
        self,
        outgoing: tuple[str, ...],
        scope: CrawlScope,
        max_depth: int,
    ) -> tuple[DiscoveredPage, ...]:
        depth = self.depth + 1

        if depth > max_depth:
            return ()

        discovered: dict[URL, DiscoveredPage] = {}

        for link in outgoing:
            if not scope.contains(link):
                continue

            try:
                address = Address.of(link)
            except InvalidURL:
                continue

            discovered.setdefault(
                address.url,
                DiscoveredPage(
                    address=address,
                    depth=depth,
                ),
            )

        return tuple(discovered.values())


class TaskStore(ABC):
    @abstractmethod
    async def find_by_page(
        self,
        archive_id: ArchiveID,
        page_id: PageID,
    ) -> Task | None: ...

    @abstractmethod
    async def fail_pending(
        self,
        archive_id: ArchiveID,
        url: URL,
        reason_code: str,
        message: str,
    ) -> None: ...
