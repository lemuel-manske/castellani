import pytest
from support.domain import FakeCaptureReservationStore, FakeCaptureTasks

from application.capture.capture_runner import CaptureLeaseLost, CaptureRunner
from domain.capture import URL


async def test_capture_commits_saved_warc_ids(
    capture_runner: CaptureRunner, capture_tasks: FakeCaptureTasks
) -> None:
    await capture_runner("archive", URL.of("https://example.com").key)

    assert capture_tasks.snapshot is not None
    assert capture_tasks.snapshot.warc_artifact_ids == ("warc-1",)


async def test_capture_commits_discovered_links(
    capture_runner: CaptureRunner, capture_tasks: FakeCaptureTasks
) -> None:
    await capture_runner("archive", URL.of("https://example.com").key)

    assert capture_tasks.links == ("https://example.com/next",)


async def test_capture_releases_reservation(
    capture_runner: CaptureRunner, reservations: FakeCaptureReservationStore
) -> None:
    await capture_runner("archive", URL.of("https://example.com").key)

    assert reservations.released


async def test_unavailable_capacity_releases_claim(
    capture_runner: CaptureRunner,
    capture_tasks: FakeCaptureTasks,
    reservations: FakeCaptureReservationStore,
) -> None:
    reservations.available = False

    with pytest.raises(CaptureLeaseLost):
        await capture_runner("archive", URL.of("https://example.com").key)

    assert capture_tasks.released
