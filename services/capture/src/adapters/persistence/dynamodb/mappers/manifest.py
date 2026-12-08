from adapters.serialization import artifact_reference
from domain.capture import (
    TASK_COMPLETED,
    TASK_FAILED,
    URL,
    ManifestFailure,
    ManifestRun,
    ManifestSnapshot,
    ManifestSource,
)

from ..records import FrontierRecord, RunRecord, SnapshotRecord


def seed_succeeded(run: RunRecord, frontier: list[FrontierRecord]) -> bool:
    if run.seed_url is None:
        raise RuntimeError("DynamoDB run record has an invalid seedUrl")

    seed_key = URL.of(run.seed_url).cannon_url

    return any(item.url_key == seed_key and item.state == TASK_COMPLETED for item in frontier)


def manifest_source(
    run: RunRecord,
    snapshots: list[SnapshotRecord],
    frontier: list[FrontierRecord],
) -> ManifestSource:
    depths = {item.url_key: item.depth for item in frontier}

    if run.seed_url is None or run.closed_at is None:
        raise RuntimeError("DynamoDB run record has incomplete manifest facts")

    return ManifestSource(
        run=ManifestRun(
            archive_id=run.archive_id,
            seed_url=run.seed_url,
            closed_at=run.closed_at,
            normalizer_version=run.normalizer_version,
            collection_id=run.collection_id,
        ),
        snapshots=tuple(snapshot_from_record(item, depths.get(item.url_key)) for item in snapshots),
        failures=tuple(
            failure for item in frontier if (failure := failure_from_record(item)) is not None
        ),
        seed_succeeded=seed_succeeded(run, frontier),
    )


def snapshot_from_record(record: SnapshotRecord, depth: int | None) -> ManifestSnapshot:
    return ManifestSnapshot(
        snapshot_id=record.snapshot_id,
        url_key=record.url_key,
        url=record.url,
        final_url=record.final_url,
        captured_at=record.captured_at,
        warc_artifacts=tuple(artifact_reference(ref) for ref in record.warc_artifacts),
        redirect_chain=record.redirect_chain,
        min_depth=depth if depth is not None else record.min_depth,
        content_type=record.content_type,
    )


def failure_from_record(record: FrontierRecord) -> ManifestFailure | None:
    if record.state != TASK_FAILED:
        return None

    return ManifestFailure(
        url_key=record.url_key,
        reason_code=record.failure_reason or "capture_failed",
    )
