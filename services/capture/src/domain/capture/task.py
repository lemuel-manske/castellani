from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

from ..roles import AggregateRoot
from .archive_id import ArchiveID
from .crawl import CrawlScope
from .discovered_page import DiscoveredPage
from .page import PageID
from .url import URL, Address, InvalidURL

type TaskStatus = Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]


def discover_pages(
    outgoing: tuple[str, ...],
    scope: CrawlScope,
    source_depth: int,
    max_depth: int,
) -> tuple[DiscoveredPage, ...]:
    depth = source_depth + 1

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


@dataclass(frozen=True)
class Task(AggregateRoot):
    archive_id: ArchiveID
    page_id: PageID

    depth: int

    status: TaskStatus = "PENDING"
    error_code: str | None = None

    def discover(
        self,
        outgoing: tuple[str, ...],
        scope: CrawlScope,
        max_depth: int,
    ) -> tuple[DiscoveredPage, ...]:
        return discover_pages(outgoing, scope, self.depth, max_depth)


class TaskStore(ABC):
    @abstractmethod
    async def find(
        self,
        archive_id: ArchiveID,
        page_id: PageID,
    ) -> Task | None: ...

    @abstractmethod
    async def fail_pending(
        self,
        archive_id: ArchiveID,
        page_id: PageID,
        reason_code: str,
        message: str,
    ) -> None: ...
