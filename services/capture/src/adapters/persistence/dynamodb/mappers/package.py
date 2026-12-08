from domain.capture import ArtifactReference, PendingPackage, PreparedPackage, PublishedPackage, artifacts
from domain.capture.crawl import MANIFEST_PUBLISHED
from domain.capture.package import (
    DECISION_COMPENSATE,
    DECISION_PUBLISH,
    PACKAGE_PENDING,
    PACKAGE_PREPARING,
    CompensatedPackage,
    CompensatingPackage,
    Package,
)

from ..records import OutboxRecord, RunRecord


class IncompletePackageState(RuntimeError):
    """Stored package history cannot supply the facts needed by the domain state."""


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


def prepared_package_from_record(
    record: RunRecord,
    history: OutboxRecord | None,
) -> PreparedPackage:
    if (
        record.package_bucket is None
        or record.package_key is None
        or record.package_digest is None
        or record.package_size_bytes is None
        or record.package_manifest_digest is None
    ):
        raise IncompletePackageState("stored package has incomplete artifact facts")

    occurred_at = record.package_prepared_at

    if occurred_at is None and history is not None:
        occurred_at = history.occurred_at

    if occurred_at is None:
        raise IncompletePackageState("legacy package needs its ArchivePrepared outbox history")

    return PreparedPackage(
        archive_id=record.archive_id,
        artifact=artifacts.ArtifactReference(
            record.package_bucket,
            record.package_key,
            record.package_digest,
            record.package_size_bytes,
        ),
        manifest_digest=record.package_manifest_digest,
        occurred_at=occurred_at,
        lease_owner=record.package_prepared_owner or "",
    )


def package_from_record(record: RunRecord, history: OutboxRecord | None) -> Package:
    if record.decision is not None:
        if record.decision_version is None:
            raise IncompletePackageState("stored package decision has no version")

        correlation_id = record.decision_correlation_id
        occurred_at = record.decision_occurred_at

        if history is not None:
            correlation_id = correlation_id or history.correlation_id
            occurred_at = occurred_at or history.occurred_at

        if correlation_id is None or occurred_at is None:
            raise IncompletePackageState("legacy package needs its decision metadata")

        if record.decision == DECISION_PUBLISH:
            if record.package_digest is None:
                raise IncompletePackageState("published package has no digest")

            return Package.of(
                PublishedPackage(
                    archive_id=record.archive_id,
                    correlation_id=correlation_id,
                    decision_version=record.decision_version,
                    package_digest=record.package_digest,
                    occurred_at=occurred_at,
                )
            )

        if record.decision == DECISION_COMPENSATE:
            if record.decision_reason_code is None:
                raise IncompletePackageState(
                    "legacy compensation needs its original reason and decision metadata backfilled"
                )

            state = (
                CompensatedPackage
                if record.compensated_version == record.decision_version
                else CompensatingPackage
            )

            return Package.of(
                state(
                    archive_id=record.archive_id,
                    correlation_id=correlation_id,
                    decision_version=record.decision_version,
                    reason_code=record.decision_reason_code,
                    occurred_at=occurred_at,
                )
            )

        raise IncompletePackageState(f"unknown stored package decision: {record.decision}")

    if record.package_digest is not None:
        return Package.of(prepared_package_from_record(record, history))

    if record.manifest_status == MANIFEST_PUBLISHED and record.package_status in (
        PACKAGE_PENDING,
        PACKAGE_PREPARING,
        None,
    ):
        return Package.of(pending_package_from_record(record))

    return Package(record.archive_id)
