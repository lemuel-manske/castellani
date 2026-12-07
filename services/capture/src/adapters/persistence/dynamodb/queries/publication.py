from __future__ import annotations

from typing import TYPE_CHECKING, Any

from adapters.serialization import artifact_document
from contracts.messages import (
    ARCHIVE_COMPENSATED_EVENT,
    ARCHIVE_PREPARED_EVENT,
    ARCHIVE_PUBLISHED_EVENT,
    ArchiveCompensatedPayload,
    ArchivePreparedPayload,
    ArchivePublishedPayload,
)
from domain.capture import (
    DECISION_COMPENSATE,
    DECISION_PUBLISH,
    MANIFEST_PUBLISHED,
    PACKAGE_PENDING,
    PACKAGE_PREPARED,
    PACKAGE_PREPARING,
    REPLAY_READY,
    CompensationDecision,
    PendingPackage,
    PreparedPackage,
    PublicationDecision,
)
from topology.tables import RUNS_TABLE

from ..records import OutboxRecord, RecordPage, RunRecord, decode_run
from .common import envelope_matches, outbox_put, with_cursor

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient
    from mypy_boto3_dynamodb.type_defs import TransactWriteItemTypeDef


def pending_package_scan() -> dict[str, Any]:
    return {
        "TableName": RUNS_TABLE,
        "FilterExpression": (
            "#manifest_status = :published "
            "AND (#package_status = :pending OR attribute_not_exists(#package_status) "
            "OR (#package_status = :preparing AND #lease < :now)) "
            "AND attribute_not_exists(#package_digest) "
            "AND attribute_not_exists(#decision) "
            "AND (attribute_not_exists(#lease) OR #lease < :now)"
        ),
        "ExpressionAttributeNames": {
            "#manifest_status": "manifestStatus",
            "#package_status": "packageStatus",
            "#package_digest": "packageDigest",
            "#decision": "decision",
            "#lease": "packageLeaseUntil",
        },
        "ExpressionAttributeValues": {
            ":published": {"S": MANIFEST_PUBLISHED},
            ":pending": {"S": PACKAGE_PENDING},
            ":preparing": {"S": PACKAGE_PREPARING},
            ":now": {"N": "0"},
        },
        "ConsistentRead": True,
    }


def pending_package_from_record(record: RunRecord) -> PendingPackage:
    if record.manifest_key is None or record.manifest_digest is None or record.closed_at is None:
        raise RuntimeError("DynamoDB run record has incomplete manifest facts")

    return PendingPackage(
        archive_id=record.archive_id,
        manifest_key=record.manifest_key,
        manifest_digest=record.manifest_digest,
        closed_at=record.closed_at,
        lease_owner=record.package_lease_owner or "",
    )


def claim_package_update(
    archive_id: str,
    now: float,
    lease_until: float,
    owner: str,
) -> dict[str, Any]:
    return {
        "TableName": RUNS_TABLE,
        "Key": {"archiveId": {"S": archive_id}},
        "UpdateExpression": "SET #status = :preparing, #lease = :lease, #owner = :owner",
        "ConditionExpression": (
            "#manifest_status = :published "
            "AND (#status = :pending OR attribute_not_exists(#status) "
            "OR (#status = :preparing AND #lease < :now)) "
            "AND attribute_not_exists(#digest) "
            "AND attribute_not_exists(#decision) "
            "AND (attribute_not_exists(#lease) OR #lease < :now)"
        ),
        "ExpressionAttributeNames": {
            "#manifest_status": "manifestStatus",
            "#status": "packageStatus",
            "#digest": "packageDigest",
            "#decision": "decision",
            "#lease": "packageLeaseUntil",
            "#owner": "packageLeaseOwner",
        },
        "ExpressionAttributeValues": {
            ":published": {"S": MANIFEST_PUBLISHED},
            ":pending": {"S": PACKAGE_PENDING},
            ":preparing": {"S": PACKAGE_PREPARING},
            ":lease": {"N": str(lease_until)},
            ":now": {"N": str(now)},
            ":owner": {"S": owner},
        },
    }


def release_package_update(archive_id: str, owner: str) -> dict[str, Any]:
    return {
        "TableName": RUNS_TABLE,
        "Key": {"archiveId": {"S": archive_id}},
        "UpdateExpression": "SET #status = :pending REMOVE #lease, #owner",
        "ConditionExpression": "#status = :preparing AND #owner = :owner",
        "ExpressionAttributeNames": {
            "#status": "packageStatus",
            "#lease": "packageLeaseUntil",
            "#owner": "packageLeaseOwner",
        },
        "ExpressionAttributeValues": {
            ":pending": {"S": PACKAGE_PENDING},
            ":preparing": {"S": PACKAGE_PREPARING},
            ":owner": {"S": owner},
        },
    }


def prepare_package_transaction(
    prepared: PreparedPackage,
    message_id: str,
    occurred_at: str,
    now: float,
) -> list[TransactWriteItemTypeDef]:
    artifact = prepared.artifact
    payload: ArchivePreparedPayload = {
        "archiveId": prepared.archive_id,
        "package": artifact_document(artifact),
        "packageDigest": artifact.sha256,
        "manifestDigest": prepared.manifest_digest,
    }

    return [
        {
            "Update": {
                "TableName": RUNS_TABLE,
                "Key": {"archiveId": {"S": prepared.archive_id}},
                "UpdateExpression": (
                    "SET #status = :prepared, #bucket = :bucket, #key = :key, "
                    "#digest = :digest, #size = :size, "
                    "#manifest_digest = :manifest_digest REMOVE #lease, #owner"
                ),
                "ConditionExpression": (
                    "#manifest_status = :published "
                    "AND (#status = :preparing OR #status = :pending) "
                    "AND attribute_not_exists(#digest) "
                    "AND attribute_not_exists(#decision) "
                    "AND #owner = :owner"
                ),
                "ExpressionAttributeNames": {
                    "#manifest_status": "manifestStatus",
                    "#status": "packageStatus",
                    "#bucket": "packageBucket",
                    "#key": "packageKey",
                    "#digest": "packageDigest",
                    "#size": "packageSizeBytes",
                    "#manifest_digest": "packageManifestDigest",
                    "#decision": "decision",
                    "#lease": "packageLeaseUntil",
                    "#owner": "packageLeaseOwner",
                },
                "ExpressionAttributeValues": {
                    ":published": {"S": MANIFEST_PUBLISHED},
                    ":preparing": {"S": PACKAGE_PREPARING},
                    ":pending": {"S": PACKAGE_PENDING},
                    ":prepared": {"S": PACKAGE_PREPARED},
                    ":owner": {"S": prepared.lease_owner},
                    ":bucket": {"S": artifact.bucket},
                    ":key": {"S": artifact.key},
                    ":digest": {"S": artifact.sha256},
                    ":size": {"N": str(artifact.size_bytes)},
                    ":manifest_digest": {"S": prepared.manifest_digest},
                },
            }
        },
        outbox_put(
            message_id=message_id,
            correlation_id=prepared.archive_id,
            message_type=ARCHIVE_PREPARED_EVENT,
            occurred_at=occurred_at,
            payload=payload,
            now=now,
        ),
    ]


def publication_transaction(
    decision: PublicationDecision,
    message_id: str,
    now: float,
) -> list[TransactWriteItemTypeDef]:
    payload: ArchivePublishedPayload = {
        "archiveId": decision.archive_id,
        "decisionVersion": decision.decision_version,
        "packageDigest": decision.package_digest,
    }

    return [
        {
            "Update": {
                "TableName": RUNS_TABLE,
                "Key": {"archiveId": {"S": decision.archive_id}},
                "UpdateExpression": (
                    "SET #decision = :publish, #decision_version = :version, "
                    "#replay_status = :ready"
                ),
                "ConditionExpression": (
                    "#package_digest = :package_digest "
                    "AND (attribute_not_exists(#decision) OR #decision = :publish) "
                    "AND (attribute_not_exists(#decision_version) OR #decision_version <= :version)"
                ),
                "ExpressionAttributeNames": {
                    "#decision": "decision",
                    "#decision_version": "decisionVersion",
                    "#replay_status": "replayStatus",
                    "#package_digest": "packageDigest",
                },
                "ExpressionAttributeValues": {
                    ":publish": {"S": DECISION_PUBLISH},
                    ":version": {"N": str(decision.decision_version)},
                    ":ready": {"S": REPLAY_READY},
                    ":package_digest": {"S": decision.package_digest},
                },
            }
        },
        outbox_put(
            message_id=message_id,
            correlation_id=decision.archive_id,
            message_type=ARCHIVE_PUBLISHED_EVENT,
            occurred_at=decision.occurred_at,
            payload=payload,
            now=now,
        ),
    ]


def compensation_update(decision: CompensationDecision) -> dict[str, Any]:
    return {
        "TableName": RUNS_TABLE,
        "Key": {"archiveId": {"S": decision.archive_id}},
        "UpdateExpression": "SET #decision = :compensate, #decision_version = :version",
        "ConditionExpression": (
            "(attribute_not_exists(#decision) OR #decision = :compensate) "
            "AND (attribute_not_exists(#decision_version) OR #decision_version <= :version)"
        ),
        "ExpressionAttributeNames": {
            "#decision": "decision",
            "#decision_version": "decisionVersion",
        },
        "ExpressionAttributeValues": {
            ":compensate": {"S": DECISION_COMPENSATE},
            ":version": {"N": str(decision.decision_version)},
        },
    }


def compensation_transaction(
    decision: CompensationDecision,
    message_id: str,
    now: float,
) -> TransactWriteItemTypeDef:
    payload: ArchiveCompensatedPayload = {
        "archiveId": decision.archive_id,
        "decisionVersion": decision.decision_version,
    }

    return outbox_put(
        message_id=message_id,
        correlation_id=decision.archive_id,
        message_type=ARCHIVE_COMPENSATED_EVENT,
        occurred_at=decision.occurred_at,
        payload=payload,
        now=now,
    )


def is_prepared_message(item: OutboxRecord, archive_id: str, digest: str) -> bool:
    return envelope_matches(
        item,
        ARCHIVE_PREPARED_EVENT,
        archive_id,
        {
            "archiveId": archive_id,
            "packageDigest": digest,
        },
    )


def is_published_message(item: OutboxRecord, decision: PublicationDecision) -> bool:
    return envelope_matches(
        item,
        ARCHIVE_PUBLISHED_EVENT,
        decision.archive_id,
        {
            "archiveId": decision.archive_id,
            "decisionVersion": decision.decision_version,
            "packageDigest": decision.package_digest,
        },
    )


def is_compensated_message(item: OutboxRecord, decision: CompensationDecision) -> bool:
    return envelope_matches(
        item,
        ARCHIVE_COMPENSATED_EVENT,
        decision.archive_id,
        {
            "archiveId": decision.archive_id,
            "decisionVersion": decision.decision_version,
        },
    )


def is_prepared_package(item: RunRecord, prepared: PreparedPackage) -> bool:
    return (
        item.package_digest == prepared.artifact.sha256
        and item.package_manifest_digest == prepared.manifest_digest
    )


def is_published_decision(item: RunRecord, decision: PublicationDecision) -> bool:
    return (
        item.decision == DECISION_PUBLISH
        and item.decision_version == decision.decision_version
        and item.package_digest == decision.package_digest
    )


def is_compensating_decision(item: RunRecord, decision: CompensationDecision) -> bool:
    return (
        item.decision == DECISION_COMPENSATE and item.decision_version == decision.decision_version
    )


def scan_pending_packages(
    client: DynamoDBClient,
    now: float,
    cursor: dict[str, Any] | None = None,
) -> RecordPage[RunRecord]:
    request = pending_package_scan()
    request["ExpressionAttributeValues"][":now"] = {"N": str(now)}

    response = client.scan(**with_cursor(request, cursor))

    return RecordPage(
        items=tuple(decode_run(item) for item in response.get("Items", ())),
        cursor=response.get("LastEvaluatedKey"),
    )


def claim_package(
    client: DynamoDBClient,
    archive_id: str,
    now: float,
    lease_until: float,
    owner: str,
) -> None:
    client.update_item(**claim_package_update(archive_id, now, lease_until, owner))


def release_package(client: DynamoDBClient, archive_id: str, owner: str) -> None:
    client.update_item(**release_package_update(archive_id, owner))


def prepare_package(
    client: DynamoDBClient,
    prepared: PreparedPackage,
    message_id: str,
    occurred_at: str,
    now: float,
) -> None:
    client.transact_write_items(
        TransactItems=prepare_package_transaction(prepared, message_id, occurred_at, now),
    )


def publish_package(
    client: DynamoDBClient,
    decision: PublicationDecision,
    message_id: str,
    now: float,
) -> None:
    client.transact_write_items(TransactItems=publication_transaction(decision, message_id, now))


def begin_compensation(client: DynamoDBClient, decision: CompensationDecision) -> None:
    client.update_item(**compensation_update(decision))


def complete_compensation(
    client: DynamoDBClient,
    decision: CompensationDecision,
    message_id: str,
    now: float,
) -> None:
    client.transact_write_items(TransactItems=[compensation_transaction(decision, message_id, now)])
