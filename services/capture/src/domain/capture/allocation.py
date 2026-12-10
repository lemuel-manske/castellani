from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Entity
from .attempt_id import CaptureAttemptID

type ReservationID = str


class InvalidReservationRenewal(ValueError):
    """Raised when a reservation renewal violates ownership or lease invariants."""


class CaptureReservationLostError(RuntimeError):
    """Raised when a reservation can no longer be renewed by its owner."""


@dataclass(frozen=True)
class CaptureReservation(Entity):
    """A fenced, time-limited reservation of one global browser-capacity slot."""

    reservation_id: ReservationID

    attempt_id: CaptureAttemptID

    fence: int
    lease_until: float

    def verify_renewal(self, renewed: "CaptureReservation", now: float) -> None:
        if (
            renewed.attempt_id != self.attempt_id
            or renewed.reservation_id != self.reservation_id
            or renewed.fence != self.fence
            or renewed.lease_until <= max(self.lease_until, now)
        ):
            raise InvalidReservationRenewal(
                "browser reservation renewal returned an invalid reservation"
            )


class CaptureReservationStore(ABC):
    @abstractmethod
    async def reserve(self, attempt_id: CaptureAttemptID) -> CaptureReservation | None: ...

    @abstractmethod
    async def renew(self, reservation: CaptureReservation) -> CaptureReservation: ...

    @abstractmethod
    async def release(self, reservation: CaptureReservation) -> None: ...
