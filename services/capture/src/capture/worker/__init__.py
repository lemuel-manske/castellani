from crawler.results import CaptureLimits

from capture.fault_injection import CaptureFaultInjection
from ports.capture import (
    AuthContextStore,
    CaptureAllocator,
    HostRateLimiter,
    TaskRepository,
)
from ports.worker import ArtifactStore, CaptureArtifact, CaptureRunner, LeaseLostError

from .runner import ConcreteCaptureWorker


def new_worker(
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    host_rate_limiter: HostRateLimiter,
    artifacts: ArtifactStore,
    auth_contexts: AuthContextStore,
    limits: CaptureLimits,
    fault_injection: CaptureFaultInjection | None = None,
) -> ConcreteCaptureWorker:
    return ConcreteCaptureWorker(
        task_repository=task_repository,
        capture_allocator=capture_allocator,
        host_rate_limiter=host_rate_limiter,
        artifacts=artifacts,
        auth_contexts=auth_contexts,
        limits=limits,
        fault_injection=fault_injection,
    )


__all__ = [
    "ArtifactStore",
    "CaptureArtifact",
    "CaptureRunner",
    "LeaseLostError",
    "new_worker",
]
