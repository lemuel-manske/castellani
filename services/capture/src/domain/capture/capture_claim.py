from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import ValueObject
from .archive_id import ArchiveID
from .attempt_id import CaptureAttemptID
from .snapshot import Snapshot
from .task import Task
from .task_id import TaskID
from .url import URL


class InvalidCaptureClaimRenewal(ValueError):
    """Raised when a renewed claim violates ownership or lease invariants."""


@dataclass(frozen=True)
class CaptureClaim(ValueObject):
    archive_id: ArchiveID
    attempt_id: CaptureAttemptID
    task_id: TaskID

    fence: int
    lease_until: float

    def verify_renewal(self, renewed: "CaptureClaim", now: float) -> None:
        if (
            renewed.archive_id != self.archive_id
            or renewed.task_id != self.task_id
            or renewed.attempt_id != self.attempt_id
            or renewed.fence != self.fence
            or renewed.lease_until <= max(self.lease_until, now)
        ):
            raise InvalidCaptureClaimRenewal("capture claim renewal returned an invalid claim")


class CaptureTasks(ABC):
    @abstractmethod
    async def claim(self, archive_id: ArchiveID, url: URL) -> CaptureClaim | None:
        """Return None only when the task is already complete; raise if unavailable."""

        ...

    @abstractmethod
    async def renew(self, claim: CaptureClaim) -> CaptureClaim: ...

    @abstractmethod
    async def get_task(self, claim: CaptureClaim) -> Task:
        """Return the claimed task, rejecting a claim that is no longer current."""

        ...

    @abstractmethod
    async def complete(
        self, claim: CaptureClaim, snapshot: Snapshot, outgoing_links: tuple[str, ...]
    ) -> None:
        """Atomically commit snapshot, discovery and task accounting if the claim is current."""

        ...

    @abstractmethod
    async def release(self, claim: CaptureClaim) -> None: ...
