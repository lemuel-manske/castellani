from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from ..roles import Entity, ValueObject
from .archive_id import ArchiveID
from .warc_artifact_id import WARCArtifactID


class WARCArtifactIntegrityError(ValueError):
    """Raised when WARC bytes differ from their durable metadata."""


@dataclass(frozen=True)
class WARC(ValueObject):
    digest: str
    content_length: int


@dataclass(frozen=True)
class WARCArtifact(Entity):
    id_: WARCArtifactID
    warc: WARC


class WARCStore(ABC):
    @abstractmethod
    async def save(self, source: Path, archive_id: ArchiveID) -> WARCArtifact:
        """Persist an immutable artifact and return its identity."""
        ...

    @abstractmethod
    async def download(self, artifact_id: WARCArtifactID, dest: Path) -> Path:
        """Download the immutable WARC and verify its digest and size."""
        ...
