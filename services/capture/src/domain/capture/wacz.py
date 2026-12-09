from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Entity, ValueObject
from .frontier import ArchiveRunID
from .manifest import CrawlManifestID

type Range = tuple[int, int | None]  # start, end

type WACZArtifactID = str


class WACZRangeNotSatisfiable(ValueError):
    """Raised when a requested range cannot be satisfied by the WACZ object."""

    def __init__(self, content_length: int) -> None:
        self.content_length = content_length


@dataclass(frozen=True)
class WACZ(ValueObject):
    fingerprint: str

    content_length: int

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, WACZ):
            return False

        return self.fingerprint == other.fingerprint


@dataclass(frozen=True)
class WACZArtifact(Entity):
    id_: WACZArtifactID

    archive_run_id: ArchiveRunID
    manifest_id: CrawlManifestID

    wacz: WACZ


class WACZStore(ABC):
    @abstractmethod
    async def read_wacz(
        self,
        id_: WACZArtifactID,
        range_: Range | None,
        fingerprint: str | None = None,
        metadata_only: bool = False,
    ) -> WACZArtifact: ...
