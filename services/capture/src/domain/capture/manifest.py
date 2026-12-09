from dataclasses import dataclass
from datetime import datetime

from ..roles import Entity
from .frontier import ArchiveRunID
from .page import PageID
from .snapshot import SnapshotID

type CrawlManifestID = str


@dataclass(frozen=True)
class CrawlManifest(Entity):
    id_: CrawlManifestID

    archive_run_id: ArchiveRunID
    snapshot_ids: tuple[SnapshotID, ...]
    failed_page_ids: tuple[PageID, ...]

    closed_at: datetime
