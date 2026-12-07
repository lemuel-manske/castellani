from abc import ABC, abstractmethod
from dataclasses import dataclass
from hashlib import sha256

from ..roles import DomainState


def new_reservation_id(attempt_id: str) -> str:
    digest = sha256(attempt_id.encode("utf-8")).hexdigest()

    return f"browser-{digest}"


class InvalidReservationRenewal(ValueError):
    """Raised when a reservation renewal violates ownership or lease invariants."""


class CaptureReservationLostError(RuntimeError):
    """Raised when a reservation can no longer be renewed by its owner."""


@dataclass(frozen=True)
class ReservedCapture(DomainState):
    """A fenced, time-limited reservation of one global browser-capacity slot."""

    attempt_id: str
    reservation_id: str
    slot_id: str
    fence: int
    lease_until: float

    def verify_renewal(self, renewed: "ReservedCapture", now: float) -> None:
        if (
            renewed.attempt_id != self.attempt_id
            or renewed.reservation_id != self.reservation_id
            or renewed.slot_id != self.slot_id
            or renewed.fence != self.fence
            or renewed.lease_until <= max(self.lease_until, now)
        ):
            raise InvalidReservationRenewal(
                "browser reservation renewal returned an invalid reservation"
            )


class CaptureAllocatorStore(ABC):
    @abstractmethod
    async def reserve(self, attempt_id: str) -> ReservedCapture | None: ...

    @abstractmethod
    async def renew(self, reservation: ReservedCapture) -> ReservedCapture: ...

    @abstractmethod
    async def release(self, reservation: ReservedCapture) -> None: ...
