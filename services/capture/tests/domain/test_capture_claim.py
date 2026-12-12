import pytest

from domain.capture import URL, CaptureClaim, InvalidCaptureClaimRenewal


def test_claim_accepts_extended_lease(capture_claim: CaptureClaim) -> None:
    renewed = capture_claim.renew(120, 90)

    assert renewed == CaptureClaim(
        archive_id=capture_claim.archive_id,
        attempt_id=capture_claim.attempt_id,
        page_id=capture_claim.page_id,
        fence=capture_claim.fence,
        lease_until=120,
    )


def test_claim_rejects_changed_attempt(capture_claim: CaptureClaim) -> None:
    renewed = CaptureClaim(
        archive_id=capture_claim.archive_id,
        attempt_id="another-attempt",
        page_id=capture_claim.page_id,
        fence=capture_claim.fence,
        lease_until=120,
    )

    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(renewed, 90)


def test_claim_rejects_expired_renewal(capture_claim: CaptureClaim) -> None:
    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.renew(120, 100)


def test_claim_rejects_non_extending_renewal(capture_claim: CaptureClaim) -> None:
    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.renew(100, 90)


def test_claim_rejects_changed_fence(capture_claim: CaptureClaim) -> None:
    renewed = CaptureClaim(
        archive_id=capture_claim.archive_id,
        attempt_id=capture_claim.attempt_id,
        page_id=capture_claim.page_id,
        fence=2,
        lease_until=120,
    )

    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(renewed, 90)


def test_claim_rejects_changed_task(capture_claim: CaptureClaim) -> None:
    renewed = CaptureClaim(
        archive_id=capture_claim.archive_id,
        attempt_id=capture_claim.attempt_id,
        page_id=URL.of("https://other.example/"),
        fence=capture_claim.fence,
        lease_until=120,
    )

    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(renewed, 90)
