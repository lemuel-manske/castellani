import asyncio
from collections.abc import AsyncIterator
from typing import cast

import pytest

from application.capture.archive_decisions import ArchiveDecisionProcessor
from application.capture.archive_finalization import PendingManifestProcessor
from application.capture.archive_preparation import ArchivePackager
from application.capture.outbox import OutboxDispatcher
from application.capture.page_tasks import PageTaskProcessor
from application.capture.start_crawls import StartCrawlProcessor
from capture import runtime as runtime_module
from capture.runtime import CaptureRuntime


@pytest.fixture
def processes() -> tuple["Process", ...]:
    return tuple(Process() for _ in range(6))


@pytest.fixture
async def runtime(processes: tuple["Process", ...]) -> AsyncIterator[CaptureRuntime]:
    runtime = CaptureRuntime(
        page_processor=cast(PageTaskProcessor, processes[0]),
        start_processor=cast(StartCrawlProcessor, processes[1]),
        packager=cast(ArchivePackager, processes[2]),
        decision_processor=cast(ArchiveDecisionProcessor, processes[3]),
        dispatcher=cast(OutboxDispatcher, processes[4]),
        pending_manifest_processor=cast(PendingManifestProcessor, processes[5]),
    )

    try:
        yield runtime
    finally:
        await runtime.stop()


async def test_runtime_is_not_ready_before_start(runtime: CaptureRuntime) -> None:
    assert runtime.ready is False


async def test_runtime_starts_all_processes(
    runtime: CaptureRuntime,
    processes: tuple["Process", ...],
) -> None:
    await runtime.start()
    await asyncio.gather(*(process.started.wait() for process in processes))

    assert (runtime.ready, tuple(process.started.is_set() for process in processes)) == (
        True,
        (True, True, True, True, True, True),
    )


async def test_runtime_stops_all_processes(
    runtime: CaptureRuntime,
    processes: tuple["Process", ...],
) -> None:
    await runtime.start()
    await asyncio.gather(*(process.started.wait() for process in processes))

    await runtime.stop()

    assert (runtime.ready, tuple(process.stopped for process in processes)) == (
        False,
        (True, True, True, True, True, True),
    )


async def test_failed_start_stops_started_processes(
    runtime: CaptureRuntime,
    processes: tuple["Process", ...],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processes[0].signal_ready = False
    monkeypatch.setattr(runtime_module, "CONSUMER_START_TIMEOUT_SECONDS", 0.01)

    with pytest.raises(TimeoutError):
        await runtime.start()

    assert (runtime.ready, tuple(process.stopped for process in processes)) == (
        False,
        (True, False, True, False, False, False),
    )


class Process:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.stopping = asyncio.Event()
        self.stopped = False
        self.signal_ready = True
        self.consumer = self
        self.publication_consumer = self
        self.compensation_consumer = self

    async def run(self, ready: asyncio.Event | None = None) -> None:
        self.started.set()

        if ready is not None and self.signal_ready:
            ready.set()

        try:
            await self.stopping.wait()
        finally:
            self.stopped = True

    def stop(self) -> None:
        self.stopping.set()
