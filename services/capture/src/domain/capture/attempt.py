from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..roles import Entity
from .task import TaskID

if TYPE_CHECKING:
    from .snapshot import SnapshotID

type CaptureAttemptID = str


@dataclass(frozen=True)
class CaptureAttempt(Entity):
    id: CaptureAttemptID

    fence: int

    task_id: TaskID
    snapshot_id: SnapshotID | None = None

    def succeded(self) -> bool:
        return self.snapshot_id is not None
