from __future__ import annotations

from dataclasses import dataclass

from ..roles import Entity
from .snapshot import SnapshotID
from .task import TaskID

type CaptureAttemptID = str


@dataclass(frozen=True)
class CaptureAttempt(Entity):
    id: CaptureAttemptID

    fence: int

    task_id: TaskID
    snapshot_id: SnapshotID | None = None

    def succeded(self) -> bool:
        return self.snapshot_id is not None
