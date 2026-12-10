import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from crawler.wacz import create_wacz, validate_wacz

from ..roles import Entity, ValueObject
from .archive_id import ArchiveID
from .manifest import CrawlManifest, CrawlManifestID
from .wacz_artifact_id import WACZArtifactID
from .warc_artifact_id import WARCArtifactID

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
    async def download_artifact(
        self,
        artifact_id: WARCArtifactID,
        dest: Path,
    ) -> Path: ...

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


class WACZArtifactFactory:
    """Builds and persists a WACZ artifact from a completed crawl manifest."""

    def __init__(self, artifacts: WACZStore, root: Path) -> None:
        self.artifacts = artifacts
        self.root = root

    async def create(self, crawl: CrawlManifest) -> WACZArtifact:
        self.root.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            root = Path(directory)

            warc_files = [
                await self.artifacts.download_artifact(
                    artifact_id,
                    root / f"warc-{index}.warc.gz",
                )
                for index, artifact_id in enumerate(crawl.warc_artifact_ids)
            ]

            wacz_path = root / "archive.wacz"

            create_wacz(warc_files, wacz_path)
            validate_wacz(wacz_path, [path.name for path in warc_files])

            return await self.artifacts.save(
                wacz_path,
                crawl.archive_id,
                crawl.id_,
            )
