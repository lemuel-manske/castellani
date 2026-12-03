from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from domain.capture import ADMISSION_CLOSED, ADMISSION_OPEN
from topology.tables import BROWSER_AUTH_TABLE, RUNS_TABLE

from ..values import number_from_item, string_from_item
from .common import transact_write_items, with_cursor

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


def read_browser_auth_item(
    client: DynamoDBClient,
    auth_id: str,
) -> dict[str, Any] | None:
    response = client.get_item(
        TableName=BROWSER_AUTH_TABLE,
        Key={"authId": {"S": auth_id}},
        ConsistentRead=True,
    )

    return cast("dict[str, Any] | None", response.get("Item"))


def put_browser_auth_import(
    client: DynamoDBClient,
    auth_id: str,
    seed_url: str,
    ciphertext: bytes,
    expires_at: float | int,
) -> None:
    client.put_item(
        TableName=BROWSER_AUTH_TABLE,
        Item={
            "authId": {"S": auth_id},
            "seedUrl": {"S": seed_url},
            "expiresAtEpoch": {"N": str(int(expires_at))},
            "ciphertext": {"B": ciphertext},
        },
        ConditionExpression="attribute_not_exists(authId)",
    )


def browser_auth_ciphertext(item: dict[str, Any]) -> bytes | None:
    ciphertext = item.get("ciphertext", {}).get("B")

    return ciphertext if isinstance(ciphertext, bytes) else None


def browser_auth_import_ciphertext(
    item: dict[str, Any],
    seed_url: str,
    now: float,
) -> bytes | None:
    if string_from_item(item, "seedUrl") != seed_url:
        return None

    if number_from_item(item, "expiresAtEpoch") <= now:
        return None

    return browser_auth_ciphertext(item)


def browser_auth_generation_item(
    archive_id: str,
    generation: int,
    ciphertext: bytes,
    expires_at: float,
) -> dict[str, Any]:
    return {
        "Put": {
            "TableName": BROWSER_AUTH_TABLE,
            "Item": {
                "authId": {"S": f"archive:{archive_id}:{generation}"},
                "ciphertext": {"B": ciphertext},
                "expiresAtEpoch": {"N": str(int(expires_at))},
            },
            "ConditionExpression": "attribute_not_exists(authId)",
        }
    }


def browser_auth_generation_delete(
    archive_id: str,
    generation: int,
) -> dict[str, Any]:
    return {
        "Delete": {
            "TableName": BROWSER_AUTH_TABLE,
            "Key": {"authId": {"S": f"archive:{archive_id}:{generation}"}},
        }
    }


def bind_browser_auth_transaction(
    archive_id: str,
    auth_id: str,
    ciphertext: bytes,
    now: float,
    expires_at: float,
) -> list[dict[str, Any]]:
    return [
        {
            "Update": {
                "TableName": BROWSER_AUTH_TABLE,
                "Key": {"authId": {"S": auth_id}},
                "UpdateExpression": (
                    "SET boundArchive = :archive, expiresAtEpoch = :retain REMOVE ciphertext"
                ),
                "ConditionExpression": ("attribute_exists(ciphertext) AND expiresAtEpoch > :now"),
                "ExpressionAttributeValues": {
                    ":archive": {"S": archive_id},
                    ":now": {"N": str(int(now))},
                    ":retain": {"N": str(int(expires_at))},
                },
            }
        },
        browser_auth_generation_item(archive_id, 1, ciphertext, expires_at),
    ]


def refresh_browser_auth(
    client: DynamoDBClient,
    archive_id: str,
    previous_generation: int,
    generation: int,
    ciphertext: bytes,
    now: float,
    expires_at: float,
) -> None:
    transact_write_items(
        client,
        [
            {
                "Update": {
                    "TableName": RUNS_TABLE,
                    "Key": {"archiveId": {"S": archive_id}},
                    "UpdateExpression": (
                        "SET authGeneration = :generation, authRefreshPending = :generation"
                    ),
                    "ConditionExpression": ("admission = :open AND authGeneration = :previous"),
                    "ExpressionAttributeValues": {
                        ":open": {"S": ADMISSION_OPEN},
                        ":previous": {"N": str(previous_generation)},
                        ":generation": {"N": str(generation)},
                    },
                }
            },
            browser_auth_generation_item(archive_id, generation, ciphertext, expires_at),
            browser_auth_generation_delete(archive_id, previous_generation),
        ],
    )


def clear_browser_auth_refresh(
    client: DynamoDBClient,
    archive_id: str,
    generation: int,
) -> None:
    client.update_item(
        TableName=RUNS_TABLE,
        Key={"archiveId": {"S": archive_id}},
        UpdateExpression="REMOVE authRefreshPending",
        ConditionExpression="authRefreshPending = :generation",
        ExpressionAttributeValues={":generation": {"N": str(generation)}},
    )


def scan_pending_browser_auth(
    client: DynamoDBClient,
    cursor: dict[str, Any] | None,
) -> dict[str, Any]:
    request: dict[str, Any] = {
        "TableName": RUNS_TABLE,
        "ProjectionExpression": "archiveId, admission, authGeneration, authRefreshPending",
        "FilterExpression": (
            "attribute_exists(authRefreshPending) OR "
            "(cookieAuth = :cookie AND admission = :closed "
            "AND attribute_not_exists(browserAuthCleaned))"
        ),
        "ExpressionAttributeValues": {
            ":cookie": {"BOOL": True},
            ":closed": {"S": ADMISSION_CLOSED},
        },
    }

    return cast("dict[str, Any]", client.scan(**with_cursor(request, cursor)))


def clean_closed_browser_auth(
    client: DynamoDBClient,
    archive_id: str,
    generation: int,
) -> None:
    transact_write_items(
        client,
        [
            browser_auth_generation_delete(archive_id, generation),
            {
                "Update": {
                    "TableName": RUNS_TABLE,
                    "Key": {"archiveId": {"S": archive_id}},
                    "UpdateExpression": (
                        "SET browserAuthCleaned = :cleaned REMOVE authRefreshPending"
                    ),
                    "ConditionExpression": "admission = :closed AND authGeneration = :gen",
                    "ExpressionAttributeValues": {
                        ":closed": {"S": ADMISSION_CLOSED},
                        ":cleaned": {"BOOL": True},
                        ":gen": {"N": str(generation)},
                    },
                }
            },
        ],
    )
