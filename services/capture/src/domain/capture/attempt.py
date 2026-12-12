from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from ..roles import Entity
from .attempt_id import CaptureAttemptID
from .snapshot_id import SnapshotID
from .task_id import TaskID


def new_attempt_id() -> CaptureAttemptID:
    return str(uuid4())


@dataclass(frozen=True)
class CaptureAttempt(Entity):
    id: CaptureAttemptID

    fence: int

    task_id: TaskID
    snapshot_id: SnapshotID | None = None

    def succeded(self) -> bool:
        return self.snapshot_id is not None
