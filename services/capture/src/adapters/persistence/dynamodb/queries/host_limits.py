from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from topology.tables import HOST_LIMITS_TABLE

from ..records import HostLimitRecord, decode_host_limit

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


def read_host_limit(client: DynamoDBClient, host: str) -> HostLimitRecord | None:
    response = client.get_item(
        TableName=HOST_LIMITS_TABLE,
        Key={"host": {"S": host}},
        ConsistentRead=True,
    )

    item = response.get("Item")

    return decode_host_limit(item) if item else None


def reserve_host_slot(
    client: DynamoDBClient,
    host: str,
    attempt_id: str,
    reserved_at: float,
    next_allowed_at: float,
    observed_next_allowed_at: Decimal | None,
) -> None:
    values: dict[str, Any] = {
        ":attempt": {"S": attempt_id},
        ":reserved": {"N": str(reserved_at)},
        ":next": {"N": str(next_allowed_at)},
    }

    if observed_next_allowed_at is None:
        condition = "attribute_not_exists(#next)"
    else:
        condition = "#next = :observed"
        values[":observed"] = {"N": str(observed_next_allowed_at)}

    client.update_item(
        TableName=HOST_LIMITS_TABLE,
        Key={"host": {"S": host}},
        UpdateExpression=("SET #attempt = :attempt, #reserved = :reserved, #next = :next"),
        ConditionExpression=condition,
        ExpressionAttributeNames={
            "#attempt": "attemptId",
            "#reserved": "reservedAt",
            "#next": "nextAllowedAt",
        },
        ExpressionAttributeValues=values,
    )
