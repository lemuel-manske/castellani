from dataclasses import replace

import pytest

from domain.capture import CaptureClaim, InvalidCaptureClaimRenewal


def test_claim_accepts_extended_lease(capture_claim: CaptureClaim) -> None:
    capture_claim.verify_renewal(replace(capture_claim, lease_until=120), 110)


def test_claim_rejects_changed_attempt(capture_claim: CaptureClaim) -> None:
    renewed = replace(
        capture_claim, attempt=replace(capture_claim.attempt, fence=2), lease_until=120
    )

    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(renewed, 110)


def test_claim_rejects_expired_renewal(capture_claim: CaptureClaim) -> None:
    with pytest.raises(InvalidCaptureClaimRenewal):
        capture_claim.verify_renewal(replace(capture_claim, lease_until=110), 110)
