from dataclasses import replace

import pytest

from domain.capture import URL, CaptureClaim, InvalidCaptureClaimRenewal


def test_claim_accepts_extended_lease(capture_claim: CaptureClaim) -> None:
    capture_claim.verify_renewal(replace(capture_claim, lease_until=120), 110)


def test_claim_rejects_changed_attempt(capture_claim: CaptureClaim) -> None:
    renewed = replace(capture_claim, attempt_id="another-attempt", lease_until=120)

    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(renewed, 110)


def test_claim_rejects_expired_renewal(capture_claim: CaptureClaim) -> None:
    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(replace(capture_claim, lease_until=110), 110)


def test_claim_rejects_changed_fence(capture_claim: CaptureClaim) -> None:
    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(replace(capture_claim, fence=2, lease_until=120), 110)


def test_claim_rejects_changed_task(capture_claim: CaptureClaim) -> None:
    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(
            replace(capture_claim, page_id=URL.of("https://other.example/"), lease_until=120), 110
        )
