from pathlib import Path

import pytest
from support.application import FakePageCapture
from support.domain import (
    FakeCaptureReservationStore,
    FakeCaptureTasks,
    FakeHostRateLimiter,
    FakePageStore,
    FakeWARCStore,
)

from application.capture.capture_runner import CaptureRunner
from application.capture.ports.worker import PageCapture
from domain.capture import CaptureReservationStore, CaptureTasks, HostRateLimiter, WARCStore


@pytest.fixture
def capture_tasks() -> CaptureTasks:
    return FakeCaptureTasks()


@pytest.fixture
def page_store() -> FakePageStore:
    return FakePageStore()


@pytest.fixture
def reservation_store() -> CaptureReservationStore:
    return FakeCaptureReservationStore()


@pytest.fixture
def host_limiter() -> HostRateLimiter:
    return FakeHostRateLimiter()


@pytest.fixture
def page_capture() -> PageCapture:
    return FakePageCapture()


@pytest.fixture
def warc_store() -> WARCStore:
    return FakeWARCStore()


@pytest.fixture
def capture_runner(
    capture_tasks: FakeCaptureTasks,
    page_store: FakePageStore,
    reservation_store: FakeCaptureReservationStore,
    host_limiter: FakeHostRateLimiter,
    page_capture: FakePageCapture,
    warc_store: FakeWARCStore,
    tmp_path: Path,
) -> CaptureRunner:
    return CaptureRunner(
        capture_tasks,
        page_store,
        reservation_store,
        host_limiter,
        page_capture,
        warc_store,
        tmp_path,
    )
