from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid4, uuid5

from ..roles import DomainState, Entity, ValueObject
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


class TaskNotFailable(ValueError):
    """Raised when a task is not failable, but tried."""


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
                identity.cannon_url,
                DiscoveredPage(identity=identity, depth=depth),
            )

        return tuple(discovered.values())


@dataclass(frozen=True)
class TaskState(DomainState):
    task: PageTask


@dataclass(frozen=True)
class PendingTask(TaskState):
    pass


@dataclass(frozen=True)
class FailedTask(TaskState):
    reason_code: str
    message: str


@dataclass(frozen=True)
class ClaimedTask(TaskState):
    attempt_id: str
    fence: int
    lease_until: float


@dataclass
class Task(Entity):
    page: PageTask

    state: TaskState = field(init=False)

    def __post_init__(self) -> None:
        self.state = PendingTask(self.page)

    @classmethod
    def of(cls, state: TaskState) -> Task:
        task = cls(state.task)
        task.state = state

        return task

    def ensure_claimed(self) -> ClaimedTask:
        if not isinstance(self.state, ClaimedTask):
            raise TaskClaimLostError("task is not claimed")

        return self.state

    def fail_unclaimed(self, now: float, reason_code: str, message: str) -> FailedTask:
        if isinstance(self.state, ClaimedTask):
            if not self.is_expired(now):
                raise TaskNotFailable("a live claim cannot be failed without its owner")

        elif not isinstance(self.state, PendingTask):
            raise TaskNotFailable("task cannot be failed without its owner in its current state")

        failed = FailedTask(self.page, reason_code, message)
        self.state = failed

        return failed

    def is_expired(self, now: float) -> bool:
        if not isinstance(self.state, ClaimedTask):
            raise TaskClaimLostError("task is not claimed")

        return self.state.lease_until <= now

    def same_owner_as(self, other: ClaimedTask) -> bool:
        if not isinstance(self.state, ClaimedTask):
            return False

        return (
            self.page.archive_id == other.task.archive_id
            and self.page.url_key == other.task.url_key
            and self.state.attempt_id == other.attempt_id
            and self.state.fence == other.fence
        )

    def verify_renewal(self, renewed: ClaimedTask, now: float) -> None:
        if (
            not isinstance(self.state, ClaimedTask)
            or renewed.attempt_id != self.state.attempt_id
            or renewed.fence != self.state.fence
            or renewed.task != self.page
            or renewed.lease_until <= max(self.state.lease_until, now)
        ):
            raise InvalidTaskClaimRenewal("task lease renewal returned an invalid claim")


class TaskStore(ABC):
    @abstractmethod
    async def claim(self, archive_id: str, url_key: str) -> Task | None: ...

    @abstractmethod
    async def renew(self, task: Task) -> Task: ...

    @abstractmethod
    async def complete(self, task: Task, outcome: CaptureOutcome) -> None: ...

    @abstractmethod
    async def fail(self, task: Task, reason_code: str, message: str) -> None: ...

    @abstractmethod
    async def fail_pending(
        self,
        archive_id: str,
        url_key: str,
        reason_code: str,
        message: str,
    ) -> None: ...

    @abstractmethod
    async def release(self, task: Task) -> None: ...

    @abstractmethod
    async def admit_discovered(
        self,
        task: Task,
        discovered_urls: tuple[str, ...],
        final_url: str | None = None,
        redirect_chain: tuple[str, ...] = (),
    ) -> None: ...
