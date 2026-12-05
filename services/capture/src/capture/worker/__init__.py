from crawler.results import CaptureLimits

from ports.artifacts import ArtifactStore
from ports.capture import (
    CaptureAllocator,
    HostRateLimiter,
    TaskRepository,
)

from .runner import ConcreteCaptureWorker


def new_worker(
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    host_rate_limiter: HostRateLimiter,
    artifacts: ArtifactStore,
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
