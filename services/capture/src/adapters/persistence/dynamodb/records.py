from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from typing import Any, cast

from contracts.types import ArtifactReferenceContract
from utils.types import JSON

from .codec import DynamoDBItem, decode_item


@dataclass(frozen=True)
class FrontierRecord:
    archive_id: str
    url_key: str
    url: str
    state: str
    depth: int = 0
    navigation_url: str | None = None
    fetch_url: str | None = None
    discovery_url: str | None = None
    identity_version: int | None = None
    attempt_id: str | None = None
    fence: int | None = None
    lease_until: float | None = None
    snapshot_id: str | None = None
    captured_at: str | None = None
    failure_reason: str | None = None
    failure_message: str | None = None
    outcome_code: str | None = None
    outgoing_links: tuple[str, ...] = ()
    missing_resources: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunRecord:
    archive_id: str
    admission: str | None = None
    seed_url: str | None = None
    max_depth: int | None = None
    max_pages: int | None = None
    admitted_pages: int = 0
    outstanding_pages: int | None = None
    completed_pages: int = 0
    failed_pages: int = 0
    allowed_origins: tuple[str, ...] = ()
    normalizer_version: str | None = None
    collection_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    closed_at: str | None = None
    manifest_status: str | None = None
    manifest_key: str | None = None
    manifest_digest: str | None = None
    package_status: str | None = None
    package_bucket: str | None = None
    package_key: str | None = None
    package_digest: str | None = None
    package_size_bytes: int | None = None
    package_manifest_digest: str | None = None
    package_lease_owner: str | None = None
    package_lease_until: float | None = None
    package_prepared_at: str | None = None
    package_prepared_owner: str | None = None
    decision: str | None = None
    decision_version: int | None = None
    decision_correlation_id: str | None = None
    decision_occurred_at: str | None = None
    decision_reason_code: str | None = None
    compensated_version: int | None = None
    replay_status: str | None = None


@dataclass(frozen=True)
class OutboxRecord:
    message_id: str
    correlation_id: str
    message_type: str
    version: int
    occurred_at: str
    payload: JSON
    status: str
    next_attempt_at: Decimal
    attempts: int = 0
    lease_token: str | None = None
    published_at: str | None = None


@dataclass(frozen=True)
class SnapshotRecord:
    snapshot_id: str
    archive_id: str
    url_key: str
    url: str
    captured_at: str
    warc_artifacts: tuple[ArtifactReferenceContract, ...]
    final_url: str = ""
    min_depth: int | None = None
    redirect_chain: tuple[str, ...] | None = None
    content_type: str | None = None
    title: str | None = None
    status_code: int | None = None


@dataclass(frozen=True)
class BrowserSlotRecord:
    slot_id: str
    fence: int | None = None
    owner_attempt_id: str | None = None
    reservation_id: str | None = None
    lease_until: float | None = None


@dataclass(frozen=True)
class HostLimitRecord:
    host: str
    next_allowed_at: Decimal
    attempt_id: str | None = None
    reserved_at: float | None = None


@dataclass(frozen=True)
class DeadLetterRecord:
    message_id: str
    message_type: str
    reason_code: str
    status: str
    recorded_at: float
    correlation_id: str | None = None
    archive_id: str | None = None
    resource_id: str | None = None
    reconciled_at: float | None = None


@dataclass(frozen=True)
class RecordPage[T]:
    items: tuple[T, ...]
    cursor: dict[str, Any] | None = None


def decode_frontier(item: DynamoDBItem) -> FrontierRecord:
    values = decode_item(item)

    if "depth" not in values:
        values["depth"] = Decimal(0)

    return FrontierRecord(
        archive_id=string(values, "archiveId"),
        url_key=string(values, "urlKey"),
        url=string(values, "url"),
        state=string(values, "state"),
        depth=integer(values, "depth"),
        navigation_url=optional_string(values, "navigationUrl"),
        fetch_url=optional_string(values, "fetchUrl"),
        discovery_url=optional_string(values, "discoveryUrl"),
        identity_version=integer(values, "identityVersion")
        if "identityVersion" in values
        else None,
        attempt_id=optional_string(values, "attemptId"),
        fence=integer(values, "fence") if "fence" in values else None,
        lease_until=timestamp(values, "leaseUntil") if "leaseUntil" in values else None,
        snapshot_id=optional_string(values, "snapshotId"),
        captured_at=optional_string(values, "capturedAt"),
        failure_reason=optional_string(values, "failureReason"),
        failure_message=optional_string(values, "failureMessage"),
        outcome_code=optional_string(values, "outcomeCode"),
        outgoing_links=strings(values, "outgoingLinks", set),
        missing_resources=strings(values, "missingResources", list),
    )


def decode_run(item: DynamoDBItem) -> RunRecord:
    values = decode_item(item)

    return RunRecord(
        archive_id=string(values, "archiveId"),
        admission=optional_string(values, "admission"),
        seed_url=optional_string(values, "seedUrl"),
        max_depth=optional_integer(values, "maxDepth"),
        max_pages=optional_integer(values, "maxPages"),
        admitted_pages=integer(values, "admittedPages") if "admittedPages" in values else 0,
        outstanding_pages=optional_integer(values, "outstandingPages"),
        completed_pages=integer(values, "completedPages") if "completedPages" in values else 0,
        failed_pages=integer(values, "failedPages") if "failedPages" in values else 0,
        allowed_origins=strings(values, "allowedOrigins", set),
        normalizer_version=optional_string(values, "normalizerVersion"),
        collection_id=optional_string(values, "collectionId"),
        created_at=optional_string(values, "createdAt"),
        updated_at=optional_string(values, "updatedAt"),
        closed_at=optional_string(values, "closedAt"),
        manifest_status=optional_string(values, "manifestStatus"),
        manifest_key=optional_string(values, "manifestKey"),
        manifest_digest=optional_string(values, "manifestDigest"),
        package_status=optional_string(values, "packageStatus"),
        package_bucket=optional_string(values, "packageBucket"),
        package_key=optional_string(values, "packageKey"),
        package_digest=optional_string(values, "packageDigest"),
        package_size_bytes=optional_integer(values, "packageSizeBytes"),
        package_manifest_digest=optional_string(values, "packageManifestDigest"),
        package_lease_owner=optional_string(values, "packageLeaseOwner"),
        package_lease_until=optional_timestamp(values, "packageLeaseUntil"),
        package_prepared_at=optional_string(values, "packagePreparedAt"),
        package_prepared_owner=optional_string(values, "packagePreparedOwner"),
        decision=optional_string(values, "decision"),
        decision_version=optional_integer(values, "decisionVersion"),
        decision_correlation_id=optional_string(values, "decisionCorrelationId"),
        decision_occurred_at=optional_string(values, "decisionOccurredAt"),
        decision_reason_code=optional_string(values, "decisionReasonCode"),
        compensated_version=optional_integer(values, "compensatedVersion"),
        replay_status=optional_string(values, "replayStatus"),
    )


def decode_outbox(item: DynamoDBItem) -> OutboxRecord:
    values = decode_item(item)
    payload = json_value(values.get("payload"), "payload")

    if not isinstance(payload, dict):
        raise RuntimeError("DynamoDB outbox record has an invalid payload")

    return OutboxRecord(
        message_id=string(values, "messageId"),
        correlation_id=string(values, "correlationId"),
        message_type=string(values, "type"),
        version=integer(values, "version"),
        occurred_at=string(values, "occurredAt"),
        payload=cast(JSON, payload),
        status=string(values, "status"),
        next_attempt_at=decimal(values, "nextAttemptAt"),
        attempts=integer(values, "attempts") if "attempts" in values else 0,
        lease_token=optional_string(values, "leaseToken"),
        published_at=optional_string(values, "publishedAt"),
    )


def decode_snapshot(item: DynamoDBItem) -> SnapshotRecord:
    values = decode_item(item)
    raw_artifacts = values.get("warcArtifacts")

    if not isinstance(raw_artifacts, list):
        raise RuntimeError("DynamoDB snapshot record has an invalid warcArtifacts")

    artifacts: list[ArtifactReferenceContract] = []

    for raw in cast(list[object], raw_artifacts):
        if not isinstance(raw, dict):
            raise RuntimeError("DynamoDB snapshot record has an invalid artifact")

        artifact = cast(dict[str, object], raw)
        artifacts.append(
            {
                "bucket": string(artifact, "bucket"),
                "key": string(artifact, "key"),
                "sha256": string(artifact, "sha256"),
                "sizeBytes": integer(artifact, "sizeBytes"),
            }
        )

    return SnapshotRecord(
        snapshot_id=string(values, "snapshotId"),
        archive_id=string(values, "archiveId"),
        url_key=string(values, "urlKey"),
        url=string(values, "url"),
        captured_at=string(values, "capturedAt"),
        warc_artifacts=tuple(artifacts),
        final_url=string(values, "finalUrl") if "finalUrl" in values else "",
        min_depth=optional_integer(values, "minDepth"),
        redirect_chain=strings(values, "redirectChain", list)
        if "redirectChain" in values
        else None,
        content_type=optional_string(values, "contentType"),
        title=optional_string(values, "title"),
        status_code=optional_integer(values, "statusCode"),
    )


def decode_browser_slot(item: DynamoDBItem) -> BrowserSlotRecord:
    values = decode_item(item)

    return BrowserSlotRecord(
        slot_id=string(values, "slotId"),
        fence=optional_integer(values, "fence"),
        owner_attempt_id=optional_string(values, "ownerAttemptId"),
        reservation_id=optional_string(values, "reservationId"),
        lease_until=optional_timestamp(values, "leaseUntil"),
    )


def decode_host_limit(item: DynamoDBItem) -> HostLimitRecord:
    values = decode_item(item)

    return HostLimitRecord(
        host=string(values, "host"),
        next_allowed_at=decimal(values, "nextAllowedAt"),
        attempt_id=optional_string(values, "attemptId"),
        reserved_at=optional_timestamp(values, "reservedAt"),
    )


def decode_dead_letter(item: DynamoDBItem) -> DeadLetterRecord:
    values = decode_item(item)

    return DeadLetterRecord(
        message_id=string(values, "messageId"),
        message_type=string(values, "type"),
        reason_code=string(values, "reasonCode"),
        status=string(values, "status"),
        recorded_at=timestamp(values, "recordedAt"),
        correlation_id=optional_string(values, "correlationId"),
        archive_id=optional_string(values, "archiveId"),
        resource_id=optional_string(values, "resourceId"),
        reconciled_at=optional_timestamp(values, "reconciledAt"),
    )


def string(values: dict[str, object], name: str) -> str:
    value = values.get(name)

    if not isinstance(value, str):
        raise RuntimeError(f"DynamoDB record has an invalid {name}")

    return value


def optional_string(values: dict[str, object], name: str) -> str | None:
    return None if name not in values else string(values, name)


def integer(values: dict[str, object], name: str) -> int:
    value = values.get(name)

    if (
        not isinstance(value, Decimal)
        or not value.is_finite()
        or value != value.to_integral_value()
    ):
        raise RuntimeError(f"DynamoDB record has an invalid {name}")

    return int(value)


def optional_integer(values: dict[str, object], name: str) -> int | None:
    return None if name not in values else integer(values, name)


def decimal(values: dict[str, object], name: str) -> Decimal:
    value = values.get(name)

    if not isinstance(value, Decimal) or not value.is_finite():
        raise RuntimeError(f"DynamoDB record has an invalid {name}")

    return value


def timestamp(values: dict[str, object], name: str) -> float:
    timestamp = float(decimal(values, name))

    if not isfinite(timestamp):
        raise RuntimeError(f"DynamoDB record has an invalid {name}")

    return timestamp


def optional_timestamp(values: dict[str, object], name: str) -> float | None:
    return None if name not in values else timestamp(values, name)


def strings(
    values: dict[str, object],
    name: str,
    collection: type[set[object]] | type[list[object]],
) -> tuple[str, ...]:
    if name not in values:
        return ()

    value = values[name]

    if not isinstance(value, collection):
        raise RuntimeError(f"DynamoDB record has an invalid {name}")

    entries = cast("set[object] | list[object]", value)
    strings: list[str] = []

    for entry in entries:
        if not isinstance(entry, str):
            raise RuntimeError(f"DynamoDB record has an invalid {name}")

        strings.append(entry)

    return tuple(sorted(strings)) if collection is set else tuple(strings)


def json_value(value: object, name: str) -> Any:
    if value is None or isinstance(value, str | bool):
        return value

    if isinstance(value, Decimal):
        if not value.is_finite():
            raise RuntimeError(f"DynamoDB record has an invalid {name}")

        if value == value.to_integral_value():
            return int(value)

        number = float(value)

        if not isfinite(number):
            raise RuntimeError(f"DynamoDB record has an invalid {name}")

        return number

    if isinstance(value, list):
        return [json_value(entry, name) for entry in cast(list[object], value)]

    if isinstance(value, dict):
        return {
            key: json_value(entry, name) for key, entry in cast(dict[str, object], value).items()
        }

    raise RuntimeError(f"DynamoDB record has an invalid {name}")
