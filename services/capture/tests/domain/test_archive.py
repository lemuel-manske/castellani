from dataclasses import replace
from datetime import UTC, datetime

import pytest

from domain.capture import (
    ARCHIVE_ACCEPTED,
    ARCHIVE_COMPENSATED,
    ARCHIVE_COMPENSATING,
    ARCHIVE_CRAWL_COMPLETED,
    ARCHIVE_WACZ_PREPARED,
    Archive,
    ArchiveAccepted,
    ArchiveCompensated,
    ArchiveDecision,
    CrawlCompleted,
    InvalidArchiveDecision,
    WACZPrepared,
)


@pytest.fixture
def crawling() -> Archive:
    return Archive("archive-1")


@pytest.fixture
def completed(crawling: Archive) -> Archive:
    return crawling.complete_crawl("manifest-1")


@pytest.fixture
def acceptance() -> ArchiveDecision:
    return ArchiveDecision("ACCEPT", datetime(2026, 1, 1, tzinfo=UTC), 1, "sha256:abc")


@pytest.fixture
def compensation() -> ArchiveDecision:
    return ArchiveDecision(
        "COMPENSATE", datetime(2026, 1, 1, tzinfo=UTC), 2, reason_code="REJECTED"
    )


@pytest.fixture
def archive() -> Archive:
    return (
        Archive("archive-1")
        .complete_crawl("manifest-1")
        .prepare_wacz("artifact-1", "sha256:abc")
    )


def test_acceptance_records_decision(archive: Archive) -> None:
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


def test_compensation_can_be_completed_idempotently(archive: Archive) -> None:
    archive = archive.apply_decision(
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


def test_conflicting_decision_is_rejected(archive: Archive) -> None:
    archive = archive.apply_decision(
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


def test_crawl_completion_records_manifest(crawling: Archive) -> None:
    completed = crawling.complete_crawl("manifest-1")

    assert (completed.state, completed.manifest_id) == (ARCHIVE_CRAWL_COMPLETED, "manifest-1")


def test_crawl_completion_does_not_mutate_original(crawling: Archive) -> None:
    crawling.complete_crawl("manifest-1")

    assert crawling.manifest_id is None


def test_repeated_crawl_completion_is_idempotent(completed: Archive) -> None:
    assert completed.complete_crawl("manifest-1") is completed


def test_conflicting_manifest_is_rejected(completed: Archive) -> None:
    with pytest.raises(InvalidArchiveDecision):
        completed.complete_crawl("manifest-2")


def test_preparation_records_artifact(completed: Archive) -> None:
    prepared = completed.prepare_wacz("artifact-1", "sha256:abc")

    assert (prepared.state, prepared.wacz_artifact_id, prepared.package_digest) == (
        ARCHIVE_WACZ_PREPARED, "artifact-1", "sha256:abc"
    )


def test_repeated_preparation_is_idempotent(archive: Archive) -> None:
    assert archive.prepare_wacz("artifact-1", "sha256:abc") is archive


def test_preparation_before_crawl_completion_is_rejected(crawling: Archive) -> None:
    with pytest.raises(InvalidArchiveDecision):
        crawling.prepare_wacz("artifact-1", "sha256:abc")


@pytest.mark.parametrize("artifact_id,digest", [("other", "sha256:abc"), ("artifact-1", "other")])
def test_conflicting_preparation_is_rejected(
    archive: Archive, artifact_id: str, digest: str
) -> None:
    with pytest.raises(InvalidArchiveDecision):
        archive.prepare_wacz(artifact_id, digest)


def test_decision_before_preparation_is_rejected(
    completed: Archive, acceptance: ArchiveDecision
) -> None:
    with pytest.raises(InvalidArchiveDecision):
        completed.apply_decision(acceptance)


def test_acceptance_with_wrong_digest_is_rejected(
    archive: Archive, acceptance: ArchiveDecision
) -> None:
    with pytest.raises(InvalidArchiveDecision):
        archive.apply_decision(replace(acceptance, package_digest="other"))


def test_repeated_decision_is_idempotent(archive: Archive, acceptance: ArchiveDecision) -> None:
    accepted = archive.apply_decision(acceptance)

    assert accepted.apply_decision(acceptance) is accepted


def test_compensation_with_wrong_version_is_rejected(
    archive: Archive, compensation: ArchiveDecision
) -> None:
    with pytest.raises(InvalidArchiveDecision):
        archive.apply_decision(compensation).complete_compensation(3)


def test_completion_without_compensation_is_rejected(archive: Archive) -> None:
    with pytest.raises(InvalidArchiveDecision):
        archive.complete_compensation(1)


@pytest.mark.parametrize("version", [0, -1])
def test_decision_requires_positive_version(acceptance: ArchiveDecision, version: int) -> None:
    with pytest.raises(ValueError):
        replace(acceptance, version=version)


def test_acceptance_requires_digest(acceptance: ArchiveDecision) -> None:
    with pytest.raises(ValueError):
        replace(acceptance, package_digest=None)


def test_compensation_requires_reason(compensation: ArchiveDecision) -> None:
    with pytest.raises(ValueError):
        replace(compensation, reason_code=None)


def test_crawl_completion_emits_event(crawling: Archive) -> None:
    completed = crawling.complete_crawl("manifest-1")

    assert completed.events == (CrawlCompleted("archive-1", "manifest-1", 1),)


def test_preparation_emits_event(completed: Archive) -> None:
    prepared = completed.without_events().prepare_wacz("artifact-1", "sha256:abc")

    assert prepared.events == (
        WACZPrepared("archive-1", "artifact-1", "manifest-1", "sha256:abc", 2),
    )


def test_acceptance_emits_event(archive: Archive, acceptance: ArchiveDecision) -> None:
    accepted = archive.without_events().apply_decision(acceptance)

    assert accepted.events == (
        ArchiveAccepted("archive-1", "sha256:abc", acceptance.occurred_at, 3, 1),
    )


def test_starting_compensation_emits_no_event(
    archive: Archive, compensation: ArchiveDecision
) -> None:
    compensating = archive.without_events().apply_decision(compensation)

    assert compensating.events == ()


def test_compensation_completion_emits_event(
    archive: Archive, compensation: ArchiveDecision
) -> None:
    compensated = archive.without_events() \
        .apply_decision(compensation).complete_compensation(2)

    assert compensated.events == (ArchiveCompensated("archive-1", 2, 4),)


def test_repeating_decision_does_not_add_event(
    archive: Archive, acceptance: ArchiveDecision
) -> None:
    accepted = archive.without_events().apply_decision(acceptance)

    assert accepted.apply_decision(acceptance).events == accepted.events


def test_clearing_events_preserves_original(archive: Archive) -> None:
    cleared = archive.without_events()

    assert cleared.events == ()
    assert len(archive.events) == 2
