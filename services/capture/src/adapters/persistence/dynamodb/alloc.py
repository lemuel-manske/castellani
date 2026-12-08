from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from botocore.exceptions import ClientError

from application.capture.ports.clock import Clock
from domain.capture import (
    CaptureReservationLostError,
    InvalidReservationRenewal,
    CaptureReservation,
    new_reservation_id,
)
from domain.capture.allocation import CaptureReservationStore

from .error_handling import raise_unless_conditional_failure
from .mappers.allocation import reservation_from_record
from .queries.alloc import (
    read_slot,
    release_slot,
    renew_slot,
    reserve_slot,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

DEFAULT_SLOT_COUNT = 10
DEFAULT_LEASE_DURATION = 60


class DynamoDBCaptureAllocator(CaptureReservationStore):
    """Coordinates fenced browser-capacity reservations through DynamoDB slot rows."""

    def __init__(
        self,
        client: DynamoDBClient,
        slot_count: int = DEFAULT_SLOT_COUNT,
        lease_duration: float = DEFAULT_LEASE_DURATION,
        clock: Clock = time.time,
    ) -> None:
        self.client = client

        self.slot_count = slot_count
        self.lease_duration = lease_duration

        self.clock = clock

    async def reserve(self, attempt_id: str) -> CaptureReservation | None:
        reservation_id = new_reservation_id(attempt_id)

        def find_existing_reservation() -> CaptureReservation | None:
            for slot_number in range(self.slot_count):
                slot_id = str(slot_number)

                item = read_slot(self.client, slot_id)

                if (
                    item is not None
                    and item.owner_attempt_id == attempt_id
                    and item.reservation_id == reservation_id
                    and item.lease_until is not None
                    and item.lease_until > self.clock()
                ):
                    return reservation_from_record(item)

            return None

        def reserve() -> CaptureReservation | None:
            existing = find_existing_reservation()

            if existing is not None:
                return existing

            for slot_number in range(self.slot_count):
                slot_id = str(slot_number)

                now = self.clock()
                lease_until = now + self.lease_duration

                try:
                    response = reserve_slot(
                        self.client,
                        slot_id,
                        attempt_id,
                        reservation_id,
                        lease_until,
                        now,
                    )
                except ClientError as error:
                    raise_unless_conditional_failure(error)

                    existing = read_slot(self.client, slot_id)

                    if (
                        existing is not None
                        and existing.owner_attempt_id == attempt_id
                        and existing.reservation_id == reservation_id
                        and existing.lease_until is not None
                        and existing.lease_until > self.clock()
                    ):
                        return reservation_from_record(existing)

                    continue

                return reservation_from_record(response)

            return None

        return await asyncio.to_thread(reserve)

    async def renew(self, reservation: CaptureReservation) -> CaptureReservation:
        def renew() -> CaptureReservation:
            now = self.clock()
            lease_until = now + self.lease_duration

            try:
                response = renew_slot(
                    self.client,
                    reservation.slot_id,
                    reservation.attempt_id,
                    reservation.reservation_id,
                    reservation.fence,
                    lease_until,
                    now,
                )
            except ClientError as error:
                raise_unless_conditional_failure(error)

                raise CaptureReservationLostError(
                    "browser capacity reservation is no longer owned"
                ) from error

            renewed = reservation_from_record(response)

            try:
                reservation.verify_renewal(renewed, now)
            except InvalidReservationRenewal as error:
                raise CaptureReservationLostError(
                    "browser capacity reservation renewal returned an invalid reservation"
                ) from error

            return renewed

        return await asyncio.to_thread(renew)

    async def release(self, reservation: CaptureReservation) -> None:
        def release() -> None:
            try:
                release_slot(
                    self.client,
                    reservation.slot_id,
                    reservation.attempt_id,
                    reservation.reservation_id,
                    reservation.fence,
                )
            except ClientError as error:
                raise_unless_conditional_failure(error)

        await asyncio.to_thread(release)
