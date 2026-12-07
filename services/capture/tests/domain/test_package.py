from dataclasses import replace

import pytest

from domain.capture import (
    ArtifactReference,
    InvalidArchiveDecision,
    PackageCommitRejected,
    PendingPackage,
    PreparedPackage,
    PublicationDecision,
)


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
def prepared() -> PreparedPackage:
    return PreparedPackage(
        archive_id="archive-1",
        artifact=ArtifactReference("packages", "package.wacz", "package-digest", 100),
        manifest_digest="manifest-digest",
        occurred_at="2027-01-15T08:01:00Z",
        lease_owner="owner-1",
    )


@pytest.fixture
def publication() -> PublicationDecision:
    return PublicationDecision(
        archive_id="archive-1",
        correlation_id="archive-1",
        decision_version=1,
        package_digest="package-digest",
        occurred_at="2027-01-15T08:02:00Z",
    )


def test_pending_package_accepts_its_prepared_result(
    pending: PendingPackage, prepared: PreparedPackage
) -> None:
    assert pending.verify_prepared(prepared) is None


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("archive_id", "archive-2"),
        ("manifest_digest", "another-manifest"),
        ("lease_owner", "another-owner"),
    ),
)
def test_pending_package_rejects_a_mismatched_result(
    pending: PendingPackage, prepared: PreparedPackage, field: str, value: str
) -> None:
    with pytest.raises(PackageCommitRejected):
        pending.verify_prepared(replace(prepared, **{field: value}))


def test_unclaimed_package_cannot_accept_a_prepared_result(
    pending: PendingPackage, prepared: PreparedPackage
) -> None:
    pending = replace(pending, lease_owner="")
    prepared = replace(prepared, lease_owner="")

    with pytest.raises(PackageCommitRejected):
        pending.verify_prepared(prepared)


def test_prepared_package_accepts_a_matching_publication(
    prepared: PreparedPackage, publication: PublicationDecision
) -> None:
    assert prepared.verify_publication(publication) is None


@pytest.mark.parametrize(
    ("field", "value"),
    (("archive_id", "archive-2"), ("package_digest", "another-package")),
)
def test_prepared_package_rejects_a_mismatched_publication(
    prepared: PreparedPackage, publication: PublicationDecision, field: str, value: str
) -> None:
    with pytest.raises(InvalidArchiveDecision):
        prepared.verify_publication(replace(publication, **{field: value}))
