from abc import ABC, abstractmethod
from dataclasses import dataclass

from .archive_id import ArchiveID
from .attempt import CaptureAttempt
from .snapshot import Snapshot
from .task import Task
from .url import URL


class InvalidCaptureClaimRenewal(ValueError):
    """Raised when a renewed claim violates ownership or lease invariants."""


@dataclass(frozen=True)
class CaptureClaim:
    task: Task
    attempt: CaptureAttempt
    lease_until: float

    def verify_renewal(self, renewed: "CaptureClaim", now: float) -> None:
        if (
            renewed.task != self.task
            or renewed.attempt != self.attempt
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
    async def complete(
        self, claim: CaptureClaim, snapshot: Snapshot, outgoing_links: tuple[str, ...]
    ) -> None:
        """Atomically commit snapshot, discovery and task accounting if the claim is current."""
        ...

    @abstractmethod
    async def release(self, claim: CaptureClaim) -> None: ...
