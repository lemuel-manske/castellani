from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid4, uuid5

from ..roles import DomainState, ValueObject
from .url import URL, InvalidURL

if TYPE_CHECKING:
    from .capture import CaptureOutcome
    from .crawl import CrawlScope, DiscoveredPage

TASK_PENDING = "PENDING"
TASK_CLAIMED = "CLAIMED"
TASK_WAITING_FOR_AUTH = "WAITING_FOR_AUTH"
TASK_COMPLETED = "COMPLETED"
TASK_FAILED = "FAILED"


def new_attempt_id() -> str:
    return str(uuid4())


def capture_page_message_id(archive_id: str, url_key: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"capture-page:{archive_id}:{url_key}"))


def page_captured_message_id(archive_id: str, snapshot_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"page-captured:{archive_id}:{snapshot_id}"))


def release_page_message_id(
    archive_id: str,
    url_key: str,
    attempt_id: str,
    fence: int,
) -> str:
    name = f"capture-page:{archive_id}:{url_key}:{attempt_id}:{fence}"

    return str(uuid5(NAMESPACE_URL, name))


class TaskClaimLostError(RuntimeError):
    """Raised when a worker no longer owns the current page-task attempt."""


class InvalidTaskClaimRenewal(ValueError):
    """Raised when a task claim renewal violates ownership or lease invariants."""


@dataclass(frozen=True)
class PageTask(ValueObject):
    """A page admitted to an archive's crawl frontier for capture."""

    archive_id: str
    url_key: str
    url: str
    depth: int

    def discover(
        self,
        urls: tuple[str, ...],
        scope: CrawlScope | None = None,
        max_depth: int | None = None,
    ) -> tuple[DiscoveredPage, ...]:
        from .crawl import DiscoveredPage

        depth = self.depth + 1

        if max_depth is not None and depth > max_depth:
            return ()

        discovered: dict[str, DiscoveredPage] = {}

        for raw_url in urls:
            if scope is not None and not scope.contains(raw_url):
                continue

            try:
                identity = URL.of(raw_url)
            except InvalidURL:
                continue

            discovered.setdefault(
                identity.url_key,
                DiscoveredPage(identity=identity, depth=depth),
            )

        return tuple(discovered.values())


@dataclass(frozen=True)
class ClaimedTask(DomainState):
    """A worker's fenced, time-limited ownership of a page task attempt."""

    task: PageTask
    attempt_id: str
    fence: int
    lease_until: float

    def is_expired(self, now: float) -> bool:
        return self.lease_until <= now

    def same_owner_as(self, other: ClaimedTask) -> bool:
        return (
            self.task.archive_id == other.task.archive_id
            and self.task.url_key == other.task.url_key
            and self.attempt_id == other.attempt_id
            and self.fence == other.fence
        )

    def verify_renewal(self, renewed: ClaimedTask, now: float) -> None:
        if (
            renewed.attempt_id != self.attempt_id
            or renewed.fence != self.fence
            or renewed.task != self.task
            or renewed.lease_until <= max(self.lease_until, now)
        ):
            raise InvalidTaskClaimRenewal("task lease renewal returned an invalid claim")


class TaskStore(ABC):
    @abstractmethod
    async def claim(self, archive_id: str, url_key: str) -> ClaimedTask | None: ...

    @abstractmethod
    async def renew(self, claim: ClaimedTask) -> ClaimedTask: ...

    @abstractmethod
    async def complete(self, outcome: CaptureOutcome) -> None: ...

    @abstractmethod
    async def fail(self, claim: ClaimedTask, reason_code: str, message: str) -> None: ...

    @abstractmethod
    async def fail_pending(
        self,
        archive_id: str,
        url_key: str,
        reason_code: str,
        message: str,
    ) -> None: ...

    @abstractmethod
    async def release(self, claim: ClaimedTask) -> None: ...

    @abstractmethod
    async def admit_discovered(
        self,
        claim: ClaimedTask,
        discovered_urls: tuple[str, ...],
        final_url: str | None = None,
        redirect_chain: tuple[str, ...] = (),
    ) -> None: ...
