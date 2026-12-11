ekrom __future__ import annotations

from dataclasses import dataclass

from ..roles import Entity
from .attempt_id import CaptureAttemptID
from .snapshot_id import SnapshotID
from .task_id import TaskID


@dataclass(frozen=True)
class CaptureAttempt(Entity):
    id: CaptureAttemptID

    fence: int

    task_id: TaskID
    snapshot_id: SnapshotID | None = None

    def succeded(self) -> bool:
        return self.snapshot_id is not None
