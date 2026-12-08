from crawler.results import CaptureLimits

from application.capture.ports.runtime import HostRateLimiter
from domain.capture.allocation import CaptureReservationStore
from domain.capture.capture import CaptureAttemptStore
from domain.capture.task import TaskStore

from .runner import ConcreteCaptureWorker


def new_worker(
    task_repository: TaskStore,
    capture_allocator: CaptureReservationStore,
    host_rate_limiter: HostRateLimiter,
    artifacts: CaptureAttemptStore,
    limits: CaptureLimits,
) -> ConcreteCaptureWorker:
    return ConcreteCaptureWorker(
        task_repository=task_repository,
        capture_allocator=capture_allocator,
        host_rate_limiter=host_rate_limiter,
        artifacts=artifacts,
        limits=limits,
    )


__all__ = [
    "new_worker",
]
