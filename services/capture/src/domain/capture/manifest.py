from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from ..roles import Entity, ValueObject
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


@dataclass(frozen=True)
class ManifestFinalizationCommand(ValueObject):
    archive_id: ArchiveID

    digest: str

    occurred_at: datetime

    captured_count: int
    failed_count: int


class CrawlManifestStore(ABC):
    @abstractmethod
    async def get(
        self,
        archive_id: ArchiveID,
    ) -> CrawlManifest | None: ...

    @abstractmethod
    async def pending(
        self,
    ) -> list[ArchiveID]: ...

    @abstractmethod
    async def commit(
        self,
        request: ManifestFinalizationCommand,
    ) -> None: ...
