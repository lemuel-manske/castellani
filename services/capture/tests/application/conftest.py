from pathlib import Path

import pytest
from application.capture.ports.worker import PageCapture
from support.application import FakePageCapture
from support.domain import (
    FakeCaptureReservationStore,
    FakeCaptureTasks,
    FakeHostRateLimiter,
    FakeWARCStore,
)

from application.capture.capture_runner import CaptureRunner
from domain.capture import CaptureReservationStore, CaptureTasks, HostRateLimiter


@pytest.fixture
def capture_tasks() -> CaptureTasks:
    return FakeCaptureTasks()


@pytest.fixture
def reservations() -> CaptureReservationStore:
    return FakeCaptureReservationStore()


@pytest.fixture
def host_limiter() -> HostRateLimiter:
    return FakeHostRateLimiter()


@pytest.fixture
def page_capture() -> PageCapture:
    return FakePageCapture()


@pytest.fixture
def warc_store() -> FakeWARCStore:
    return FakeWARCStore()


@pytest.fixture
def capture_runner(
    capture_tasks: FakeCaptureTasks,
    reservations: FakeCaptureReservationStore,
    host_rate_limiter: FakeHostRateLimiter,
    page_capture: FakePageCapture,
    warc_store: FakeWARCStore,
    tmp_path: Path
) -> CaptureRunner:
    return CaptureRunner(
        capture_tasks,
        reservations,
        host_rate_limiter,
        page_capture,
        warc_store,
        tmp_path,
    )
