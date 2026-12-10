from datetime import UTC, datetime

import pytest

from domain.capture import (
    ARCHIVE_ACCEPTED,
    ARCHIVE_COMPENSATED,
    ARCHIVE_COMPENSATING,
    Archive,
    ArchiveDecision,
    InvalidArchiveDecision,
)


def prepared_archive() -> Archive:
    return (
        Archive("archive-1")
        .complete_crawl("manifest-1")
        .prepare_wacz("artifact-1", "sha256:abc")
    )


def test_acceptance_records_decision() -> None:
    archive = prepared_archive()
    decision = ArchiveDecision(
        version=1,
        kind="ACCEPT",
        occurred_at=datetime.now(UTC),
        package_digest="sha256:abc",
    )

    accepted = archive.apply_decision(decision)

    assert accepted.state == ARCHIVE_ACCEPTED
    assert accepted.decision == decision
    assert archive.decision is None


def test_compensation_can_be_completed_idempotently() -> None:
    archive = prepared_archive().apply_decision(
        ArchiveDecision(
            version=2,
            kind="COMPENSATE",
            occurred_at=datetime.now(UTC),
            reason_code="REJECTED",
        )
    )

    assert archive.state == ARCHIVE_COMPENSATING

    compensated = archive.complete_compensation(2)

    assert compensated.state == ARCHIVE_COMPENSATED
    assert compensated.complete_compensation(2) is compensated


def test_conflicting_decision_is_rejected() -> None:
    archive = prepared_archive().apply_decision(
        ArchiveDecision(
            version=1,
            kind="ACCEPT",
            occurred_at=datetime.now(UTC),
            package_digest="sha256:abc",
        )
    )

    with pytest.raises(InvalidArchiveDecision):
        archive.apply_decision(
            ArchiveDecision(
                version=2,
                kind="COMPENSATE",
                occurred_at=datetime.now(UTC),
                reason_code="REJECTED",
            )
        )
