from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from ..roles import Entity
from .archive_id import ArchiveID
from .manifest_id import CrawlManifestID
from .page import PageID
from .snapshot_id import SnapshotID
from .warc_artifact_id import WARCArtifactID


@dataclass(frozen=True)
class CrawlManifest(Entity):
    id_: CrawlManifestID

    archive_id: ArchiveID

    failed_page_ids: tuple[PageID, ...]
    snapshot_ids: tuple[SnapshotID, ...]
    warc_artifact_ids: tuple[WARCArtifactID, ...]

    closed_at: datetime

    def succeded(self) -> bool:
        return len(self.snapshot_ids) > 0


class CrawlManifestStore(ABC):
    @abstractmethod
    async def get(
        self,
        archive_id: ArchiveID,
    ) -> CrawlManifest | None:
        """Return the closed crawl's manifest, whether or not it has been saved."""
        ...

    @abstractmethod
    async def pending(
        self,
    ) -> list[ArchiveID]:
        """Return closed crawls until their Archive records the saved manifest."""
        ...

    @abstractmethod
    async def save(
        self,
        manifest: CrawlManifest,
    ) -> None:
        """Persist the immutable manifest; saving the same manifest again is a no-op."""
        ...
