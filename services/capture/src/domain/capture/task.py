from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from typing import Final, Literal

from ..roles import AggregateRoot, DomainEvent
from .archive_id import ArchiveID
from .crawl import CrawlScope
from .discovered_page import DiscoveredPage
from .page import PageID
from .snapshot import Snapshot
from .url import URL, Address, InvalidURL

TASK_PENDING: Final = "PENDING"
TASK_RUNNING: Final = "RUNNING"
TASK_COMPLETED: Final = "COMPLETED"
TASK_FAILED: Final = "FAILED"

type TaskStatus = Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]


@dataclass(frozen=True)
class TaskCaptured(DomainEvent):
    snapshot: Snapshot
    outgoing_links: tuple[str, ...]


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

    status: TaskStatus = TASK_PENDING
    error_code: str | None = None

    events: tuple[TaskCaptured, ...] = field(default=(), compare=False, repr=False)

    def start(self) -> Task:
        if self.status != TASK_PENDING:
            raise ValueError("task is not pending")

        return replace(self, status=TASK_RUNNING)

    def complete(self, snapshot: Snapshot, outgoing_links: tuple[str, ...]) -> Task:
        if self.status != TASK_RUNNING:
            raise ValueError("task is not running")

        if snapshot.archive_id != self.archive_id or snapshot.page_id != self.page_id:
            raise ValueError("snapshot does not belong to task")

        return replace(
            self,
            status=TASK_COMPLETED,
            events=(*self.events, TaskCaptured(snapshot, outgoing_links)),
        )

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
