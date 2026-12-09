import asyncio
import logging
import random
from dataclasses import dataclass

logger = logging.getLogger(__name__)


class InjectedCaptureFailure(RuntimeError):
    reason_code = "injected_dependency_failure"


@dataclass(frozen=True)
class CaptureFaultInjection:
    latency_seconds: float = 0.0
    failure_rate: float = 0.0
    archive_id: str = ""
    point: str = "capture.page"

    async def before_capture(self, archive_id: str, task_id: str) -> None:
        if self.point != "capture.page":
            return

        await self.inject(archive_id, task_id)

    async def after_artifact_persisted(self, archive_id: str, task_id: str) -> None:
        if self.point != "capture.artifact_persisted":
            return

        await self.inject(archive_id, task_id)

    async def inject(self, archive_id: str, task_id: str) -> None:
        if self.archive_id and self.archive_id != archive_id:
            return

        if self.latency_seconds == 0 and self.failure_rate == 0:
            return

        injected_failure = self.failure_rate == 1 or (
            self.failure_rate > 0 and random.random() < self.failure_rate
        )

        logger.warning(
            "capture dependency fault injected",
            extra={
                "fault_point": self.point,
                "archive_id": archive_id,
                "task_id": task_id,
                "latency_seconds": self.latency_seconds,
                "failure": injected_failure,
            },
        )

        if self.latency_seconds > 0:
            await asyncio.sleep(self.latency_seconds)

        if injected_failure:
            raise InjectedCaptureFailure("injected capture dependency failure")
