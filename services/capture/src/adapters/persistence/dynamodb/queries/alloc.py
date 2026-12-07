from __future__ import annotations

from typing import TYPE_CHECKING

from domain.capture import CaptureReservation
from topology.tables import BROWSER_SLOTS_TABLE

from ..records import BrowserSlotRecord, decode_browser_slot
from .common import reservation_condition

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


def read_slot(client: DynamoDBClient, slot_id: str) -> BrowserSlotRecord | None:
    response = client.get_item(
        TableName=BROWSER_SLOTS_TABLE,
        Key={"slotId": {"S": slot_id}},
        ConsistentRead=True,
    )

    item = response.get("Item")

    return decode_browser_slot(item) if item else None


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


def reserve_slot(
    client: DynamoDBClient,
    slot_id: str,
    attempt_id: str,
    reservation_id: str,
    lease_until: float,
    now: float,
) -> BrowserSlotRecord:
    response = client.update_item(
        TableName=BROWSER_SLOTS_TABLE,
        Key={"slotId": {"S": slot_id}},
        UpdateExpression=(
            "SET #owner = :attempt, #reservation = :reservation, "
            "#lease = :lease, #fence = if_not_exists(#fence, :zero) + :one"
        ),
        ConditionExpression="attribute_not_exists(#owner) OR #lease <= :now",
        ExpressionAttributeNames={
            "#owner": "ownerAttemptId",
            "#reservation": "reservationId",
            "#lease": "leaseUntil",
            "#fence": "fence",
        },
        ExpressionAttributeValues={
            ":attempt": {"S": attempt_id},
            ":reservation": {"S": reservation_id},
            ":lease": {"N": str(lease_until)},
            ":now": {"N": str(now)},
            ":zero": {"N": "0"},
            ":one": {"N": "1"},
        },
        ReturnValues="ALL_NEW",
    )

    return decode_browser_slot(response["Attributes"])


def renew_slot(
    client: DynamoDBClient,
    slot_id: str,
    attempt_id: str,
    reservation_id: str,
    fence: int,
    lease_until: float,
    now: float,
) -> BrowserSlotRecord:
    condition, names, values = reservation_condition(
        attempt_id,
        reservation_id,
        fence,
        now,
        lease_until,
    )

    response = client.update_item(
        TableName=BROWSER_SLOTS_TABLE,
        Key={"slotId": {"S": slot_id}},
        UpdateExpression="SET #lease = :lease",
        ConditionExpression=condition,
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
        ReturnValues="ALL_NEW",
    )

    return decode_browser_slot(response["Attributes"])


def release_slot(
    client: DynamoDBClient,
    slot_id: str,
    attempt_id: str,
    reservation_id: str,
    fence: int,
) -> None:
    condition, names, values = reservation_condition(attempt_id, reservation_id, fence)

    client.update_item(
        TableName=BROWSER_SLOTS_TABLE,
        Key={"slotId": {"S": slot_id}},
        UpdateExpression="REMOVE #owner, #reservation, #lease",
        ConditionExpression=condition,
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )
