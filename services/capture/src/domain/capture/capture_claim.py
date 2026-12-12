from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import ValueObject
from .archive_id import ArchiveID
from .attempt_id import CaptureAttemptID
from .page import PageID
from .snapshot import Snapshot
from .task import Task
from .url import URL


class InvalidCaptureClaimRenewal(ValueError):
    """Raised when a renewed claim violates ownership or lease invariants."""


@dataclass(frozen=True)
class CaptureClaim(ValueObject):
    archive_id: ArchiveID
    attempt_id: CaptureAttemptID
    page_id: PageID

    fence: int

    lease_until: float

    def update_fence(self, new_fence: int) -> "CaptureClaim":
        return CaptureClaim(
            archive_id=self.archive_id,
            attempt_id=self.attempt_id,
            page_id=self.page_id,
            fence=new_fence,
            lease_until=self.lease_until,
        )

    def renew(self, lease_until: float, now: float) -> "CaptureClaim":
        renewed = CaptureClaim(
            archive_id=self.archive_id,
            attempt_id=self.attempt_id,
            page_id=self.page_id,
            fence=self.fence,
            lease_until=lease_until,
        )

        self.verify_renewal(renewed, now)

        return renewed

    def verify_renewal(self, renewed: "CaptureClaim", now: float) -> None:
        if (
            self.lease_until <= now
            or renewed.archive_id != self.archive_id
            or renewed.page_id != self.page_id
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
        """Complete the task and durably record its capture event if the claim is current."""

        ...

    @abstractmethod
    async def release(self, claim: CaptureClaim) -> None: ...
