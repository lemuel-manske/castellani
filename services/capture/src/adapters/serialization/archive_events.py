import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from contracts.messages import (
    ARCHIVE_COMPENSATED_EVENT,
    ARCHIVE_PREPARED_EVENT,
    ARCHIVE_PUBLISHED_EVENT,
    CRAWL_COMPLETED_EVENT,
)
from contracts.types import ArtifactReferenceContract
from domain.capture import (
    ArchiveAccepted,
    ArchiveCompensated,
    ArchiveEvent,
    ArchiveID,
    CrawlCompleted,
    CrawlManifest,
    CrawlManifestID,
    WACZArtifactID,
    WACZPrepared,
)


class ArchiveEventReferences(ABC):
    """Resolve immutable artifacts needed by Coordinator message contracts."""

    @abstractmethod
    async def manifest(
        self, archive_id: ArchiveID, manifest_id: CrawlManifestID
    ) -> tuple[CrawlManifest, ArtifactReferenceContract]:
        """Return the persisted manifest and its matching storage reference."""

        ...

    @abstractmethod
    async def wacz(
        self, archive_id: ArchiveID, artifact_id: WACZArtifactID
    ) -> ArtifactReferenceContract:
        """Return the persisted WACZ reference for this archive and artifact."""

        ...


@dataclass(frozen=True)
class SerializedArchiveEvent:
    message_id: str
    message_type: str
    envelope: bytes


class ArchiveEventSerializer:
    """Translate domain facts to immutable Coordinator outbox messages."""

    def __init__(self, references: ArchiveEventReferences) -> None:
        self.references = references

    async def serialize(
        self, event: ArchiveEvent, recorded_at: datetime
    ) -> SerializedArchiveEvent:
        match event:
            case CrawlCompleted():
                return await serialize_crawl_completed(event, self.references)
            case WACZPrepared():
                return await serialize_wacz_prepared(event, self.references, recorded_at)
            case ArchiveAccepted():
                return serialize_archive_accepted(event)
            case ArchiveCompensated():
                return serialize_archive_compensated(event, recorded_at)


async def resolve_manifest(
    references: ArchiveEventReferences, archive_id: ArchiveID, manifest_id: CrawlManifestID
) -> tuple[CrawlManifest, ArtifactReferenceContract]:
    manifest, reference = await references.manifest(archive_id, manifest_id)

    if manifest.archive_id != archive_id or manifest.id_ != manifest_id:
        raise ValueError("manifest does not match the archive event")

    return manifest, reference


async def serialize_crawl_completed(
    event: CrawlCompleted, references: ArchiveEventReferences
) -> SerializedArchiveEvent:
    manifest, reference = await resolve_manifest(references, event.archive_id, event.manifest_id)
    return serialize_event(
        archive_id=event.archive_id,
        message_type=CRAWL_COMPLETED_EVENT,
        identity=f"crawl-completed:{event.archive_id}",
        occurred_at=manifest.closed_at,
        payload={
            "archiveId": event.archive_id,
            "manifest": reference,
            "manifestDigest": reference["sha256"],
            "seedSucceeded": manifest.succeded(),
            "capturedCount": len(manifest.snapshot_ids),
            "failedCount": len(manifest.failed_page_ids),
        },
    )


async def serialize_wacz_prepared(
    event: WACZPrepared, references: ArchiveEventReferences, recorded_at: datetime
) -> SerializedArchiveEvent:
    manifest, manifest_reference = await resolve_manifest(
        references, event.archive_id, event.manifest_id
    )
    if not manifest.succeded():
        raise ValueError("cannot publish a WACZ for an unsuccessful crawl")

    artifact = await references.wacz(event.archive_id, event.artifact_id)

    if artifact["sha256"] != event.digest:
        raise ValueError("WACZ digest does not match the prepared event")

    return serialize_event(
        archive_id=event.archive_id,
        message_type=ARCHIVE_PREPARED_EVENT,
        identity=f"archive-prepared:{event.archive_id}:{manifest_reference['sha256']}",
        occurred_at=recorded_at,
        payload={
            "archiveId": event.archive_id,
            "package": artifact,
            "packageDigest": event.digest,
            "manifestDigest": manifest_reference["sha256"],
        },
    )


def serialize_archive_accepted(event: ArchiveAccepted) -> SerializedArchiveEvent:
    return serialize_event(
        archive_id=event.archive_id,
        message_type=ARCHIVE_PUBLISHED_EVENT,
        identity=f"archive-published:{event.archive_id}:{event.decision_version}",
        occurred_at=event.occurred_at,
        payload={
            "archiveId": event.archive_id,
            "decisionVersion": event.decision_version,
            "packageDigest": event.digest,
        },
    )


def serialize_archive_compensated(
    event: ArchiveCompensated, recorded_at: datetime
) -> SerializedArchiveEvent:
    return serialize_event(
        archive_id=event.archive_id,
        message_type=ARCHIVE_COMPENSATED_EVENT,
        identity=f"archive-compensated:{event.archive_id}:{event.decision_version}",
        occurred_at=recorded_at,
        payload={
            "archiveId": event.archive_id,
            "decisionVersion": event.decision_version,
        },
    )


def serialize_event(
    archive_id: ArchiveID,
    message_type: str,
    identity: str,
    occurred_at: datetime,
    payload: dict[str, object],
) -> SerializedArchiveEvent:
    if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
        raise ValueError("event timestamp must be timezone-aware")

    message_id = str(uuid5(NAMESPACE_URL, identity))

    envelope = {
        "messageId": message_id,
        "correlationId": archive_id,
        "type": message_type,
        "version": 1,
        "occurredAt": occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "payload": payload,
    }

    return SerializedArchiveEvent(
        message_id=message_id,
        message_type=message_type,
        envelope=json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode(),
    )
