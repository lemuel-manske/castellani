from domain.capture import CaptureReservation

from ..records import BrowserSlotRecord


def reservation_from_record(record: BrowserSlotRecord) -> CaptureReservation:
    if (
        record.owner_attempt_id is None
        or record.reservation_id is None
        or record.fence is None
        or record.lease_until is None
    ):
        raise RuntimeError("DynamoDB returned an invalid browser slot")

    return CaptureReservation(
        attempt_id=record.owner_attempt_id,
        reservation_id=record.reservation_id,
        slot_id=record.slot_id,
        fence=record.fence,
        lease_until=record.lease_until,
    )
