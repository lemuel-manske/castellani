from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..roles import Entity
from .archive import ArchiveID
from .attempt import CaptureAttemptID
from .page import PageID
from .url import URL
from .wacz import WARCArtifactID

type SnapshotID = str


@dataclass(frozen=True)
class Snapshot(Entity):
    id_: SnapshotID

    page_id: PageID
    archive_id: ArchiveID
    capture_attempt_id: CaptureAttemptID

    captured_at: datetime

    url: URL

    warc_artifact_ids: tuple[WARCArtifactID, ...]

    missing_resources: tuple[str, ...] = ()
