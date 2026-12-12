from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from ..roles import Entity
from .archive_id import ArchiveID
from .attempt_id import CaptureAttemptID
from .page import PageID
from .snapshot_id import SnapshotID


def new_attempt_id() -> CaptureAttemptID:
    return str(uuid4())


@dataclass(frozen=True)
class CaptureAttempt(Entity):
    id: CaptureAttemptID

    fence: int

    archive_id: ArchiveID
    page_id: PageID
    snapshot_id: SnapshotID | None = None

    def succeded(self) -> bool:
        return self.snapshot_id is not None
