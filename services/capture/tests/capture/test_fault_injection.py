import pytest

from capture.fault_injection import CaptureFaultInjection, InjectedCaptureFailure


async def test_fault_injection_is_disabled_by_default() -> None:
    await CaptureFaultInjection().before_capture("archive-1", "task-1")


async def test_fault_injection_can_be_limited_to_one_archive() -> None:
    fault_injection = CaptureFaultInjection(
        failure_rate=1.0,
        archive_id="archive-1",
    )

    await fault_injection.before_capture("archive-2", "task-1")


async def test_fault_injection_can_fail_every_capture_for_an_archive() -> None:
    fault_injection = CaptureFaultInjection(
        failure_rate=1.0,
        archive_id="archive-1",
    )

    with pytest.raises(InjectedCaptureFailure):
        await fault_injection.before_capture("archive-1", "task-1")


async def test_fault_injection_can_fail_after_artifact_is_persisted() -> None:
    fault_injection = CaptureFaultInjection(
        failure_rate=1.0,
        point="capture.artifact_persisted",
    )

    await fault_injection.before_capture("archive-1", "task-1")

    with pytest.raises(InjectedCaptureFailure):
        await fault_injection.after_artifact_persisted("archive-1", "task-1")
