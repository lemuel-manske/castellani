from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..roles import Entity
from .attempt import CaptureAttemptID
from .frontier import ArchiveRunID
from .page import PageID
from .url import URL

type SnapshotID = str
type WARCArtifactID = str


@dataclass(frozen=True)
class Snapshot(Entity):
    id_: SnapshotID

    page_id: PageID
    archive_run_id: ArchiveRunID
    capture_attempt_id: CaptureAttemptID

    captured_at: datetime

    url: URL

    warc_artifact_ids: tuple[WARCArtifactID, ...]

    missing_resources: tuple[str, ...] = ()
