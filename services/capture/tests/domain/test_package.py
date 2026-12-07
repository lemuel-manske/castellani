from dataclasses import replace

import pytest

from domain.capture import (
    ArtifactReference,
    CompensatedPackage,
    CompensatingPackage,
    InvalidArchiveDecision,
    Package,
    PackageCommitRejected,
    PendingPackage,
    PreparedPackage,
    PublishedPackage,
)

PREPARED_AT = "2027-01-15T08:01:00Z"
DECIDED_AT = "2027-01-15T08:02:00Z"

ARTIFACT = ArtifactReference("packages", "package.wacz", "package-digest", 100)


@pytest.fixture
def pending() -> PendingPackage:
    return PendingPackage(
        archive_id="archive-1",
        manifest_key="manifest.json",
        manifest_digest="manifest-digest",
        closed_at="2027-01-15T08:00:00Z",
        lease_owner="owner-1",
    )


@pytest.fixture
def package(pending: PendingPackage) -> Package:
    return Package.restore(pending)


@pytest.fixture
def prepared(package: Package) -> Package:
    package.prepare(ARTIFACT, PREPARED_AT)

    return package


def test_preparation_constructs_the_next_state(package: Package) -> None:
    package.prepare(ARTIFACT, PREPARED_AT)

    assert package.state == PreparedPackage(
        archive_id="archive-1",
        artifact=ARTIFACT,
        manifest_digest="manifest-digest",
        occurred_at=PREPARED_AT,
        lease_owner="owner-1",
    )


def test_preparation_returns_the_new_current_state(package: Package) -> None:
    assert package.prepare(ARTIFACT, PREPARED_AT) is package.state


def test_unclaimed_package_cannot_be_prepared(pending: PendingPackage) -> None:
    package = Package.restore(replace(pending, lease_owner=""))

    with pytest.raises(PackageCommitRejected):
        package.prepare(ARTIFACT, PREPARED_AT)


def test_preparation_cannot_be_repeated(prepared: Package) -> None:
    with pytest.raises(PackageCommitRejected):
        prepared.prepare(ARTIFACT, PREPARED_AT)


def test_publication_constructs_the_next_state(prepared: Package) -> None:
    prepared.publish(
        package_digest="package-digest",
        decision_version=1,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    assert prepared.state == PublishedPackage(
        archive_id="archive-1",
        correlation_id="archive-1",
        decision_version=1,
        package_digest="package-digest",
        occurred_at=DECIDED_AT,
    )


def test_failed_publication_preserves_the_current_state(prepared: Package) -> None:
    previous = prepared.state

    with pytest.raises(InvalidArchiveDecision):
        prepared.publish(
            package_digest="other",
            decision_version=1,
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )

    assert prepared.state is previous


@pytest.mark.parametrize("version", (0, 1, 2))
def test_published_package_rejects_publication_without_changing_state(
    prepared: Package, version: int
) -> None:
    previous = prepared.publish(
        package_digest="package-digest",
        decision_version=1,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )
    with pytest.raises(InvalidArchiveDecision):
        prepared.publish(
            package_digest="package-digest",
            decision_version=version,
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )

    assert prepared.state is previous


def test_compensation_cannot_replace_publication(prepared: Package) -> None:
    prepared.publish(
        package_digest="package-digest",
        decision_version=1,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    with pytest.raises(InvalidArchiveDecision):
        prepared.compensate(
            decision_version=2,
            reason_code="cancelled",
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )


def test_publication_cannot_replace_an_already_published_digest(prepared: Package) -> None:
    previous = prepared.publish(
        package_digest="package-digest",
        decision_version=1,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    with pytest.raises(InvalidArchiveDecision):
        prepared.publish(
            package_digest="other",
            decision_version=2,
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )

    assert prepared.state is previous


def test_published_package_recognizes_an_equivalent_version(prepared: Package) -> None:
    published = prepared.publish(
        package_digest="package-digest",
        decision_version=1,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    assert (
        published.revise(
            package_digest="package-digest",
            decision_version=1,
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )
        is published
    )


def test_publication_revision_preserves_identity_and_updates_version(prepared: Package) -> None:
    published = prepared.publish(
        package_digest="package-digest",
        decision_version=1,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    assert published.revise(
        package_digest="package-digest",
        decision_version=2,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    ) == replace(published, decision_version=2)


@pytest.mark.parametrize(("digest", "version"), (("different-digest", 2), ("package-digest", 0)))
def test_publication_revision_rejects_conflicts(
    prepared: Package, digest: str, version: int
) -> None:
    published = prepared.publish(
        package_digest="package-digest",
        decision_version=1,
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    with pytest.raises(InvalidArchiveDecision):
        published.revise(
            package_digest=digest,
            decision_version=version,
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )


@pytest.mark.parametrize("phase", ("unprepared", "pending", "prepared"))
def test_compensation_can_begin_before_publication(pending: PendingPackage, phase: str) -> None:
    package = Package("archive-1") if phase == "unprepared" else Package.restore(pending)

    if phase == "prepared":
        package.prepare(ARTIFACT, PREPARED_AT)

    package.compensate(
        decision_version=1,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    assert package.state == CompensatingPackage(
        archive_id="archive-1",
        correlation_id="archive-1",
        decision_version=1,
        reason_code="cancelled",
        occurred_at=DECIDED_AT,
    )


def test_cleanup_completion_transitions_to_compensated(package: Package) -> None:
    package.compensate(
        decision_version=1,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )
    package.complete()

    assert package.state == CompensatedPackage(
        archive_id="archive-1",
        correlation_id="archive-1",
        decision_version=1,
        reason_code="cancelled",
        occurred_at=DECIDED_AT,
    )


@pytest.mark.parametrize("cleanup_finished", (False, True))
def test_compensation_replay_preserves_current_state(
    package: Package, cleanup_finished: bool
) -> None:
    package.compensate(
        decision_version=1,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    if cleanup_finished:
        package.complete()

    previous = package.state
    package.compensate(
        decision_version=1,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    assert package.state is previous


def test_newer_compensation_requires_cleanup_again(package: Package) -> None:
    package.compensate(
        decision_version=1,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )
    package.complete()
    package.compensate(
        decision_version=2,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    assert type(package.state) is CompensatingPackage


def test_compensation_versions_cannot_decrease(package: Package) -> None:
    package.compensate(
        decision_version=2,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    with pytest.raises(InvalidArchiveDecision):
        package.compensate(
            decision_version=1,
            reason_code="cancelled",
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )


def test_compensation_states_reject_publication(package: Package) -> None:
    package.compensate(
        decision_version=1,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )

    with pytest.raises(InvalidArchiveDecision):
        package.publish(
            package_digest="package-digest",
            decision_version=2,
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )


def test_pending_package_rejects_publication(package: Package) -> None:
    with pytest.raises(InvalidArchiveDecision):
        package.publish(
            package_digest="package-digest",
            decision_version=1,
            correlation_id="archive-1",
            occurred_at=DECIDED_AT,
        )


def test_cleanup_cannot_finish_before_compensation(package: Package) -> None:
    with pytest.raises(InvalidArchiveDecision):
        package.complete()


def test_cleanup_completion_is_repeatable(package: Package) -> None:
    package.compensate(
        decision_version=1,
        reason_code="cancelled",
        correlation_id="archive-1",
        occurred_at=DECIDED_AT,
    )
    completed = package.complete()

    assert package.complete() is completed
