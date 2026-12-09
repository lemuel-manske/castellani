from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from ..roles import Entity, ValueObject
from .ids import ArchiveID, CrawlManifestID, WACZArtifactID

type Range = tuple[int, int | None]  # start, end


class WACZRangeNotSatisfiable(ValueError):
    """Raised when a requested range cannot be satisfied by the WACZ object."""

    def __init__(self, content_length: int) -> None:
        self.content_length = content_length


@dataclass(frozen=True)
class WACZ(ValueObject):
    digest: str

    content_length: int

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, WACZ):
            return False

        return self.digest == other.digest


@dataclass(frozen=True)
class WACZArtifact(Entity):
    id_: WACZArtifactID

    archive_id: ArchiveID
    manifest_id: CrawlManifestID

    wacz: WACZ


class WACZStore(ABC):
    @abstractmethod
    async def save(
        self,
        source: Path,
        archive_id: ArchiveID,
        manifest_id: CrawlManifestID,
    ) -> WACZArtifact: ...

    @abstractmethod
    async def delete(
        self,
        archive_id: ArchiveID,
    ) -> None: ...

    @abstractmethod
    async def download(
        self,
        archive_id: ArchiveID,
        dest: Path,
    ) -> Path: ...

    @abstractmethod
    async def get(
        self,
        archive_id: ArchiveID,
    ) -> WACZArtifact: ...

    @abstractmethod
    async def read(
        self,
        id_: WACZArtifactID,
        range_: Range | None,
        digest: str | None = None,
        metadata_only: bool = False,
    ) -> WACZArtifact: ...
