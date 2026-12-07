from domain.capture import PendingPackage

from ..records import RunRecord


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
