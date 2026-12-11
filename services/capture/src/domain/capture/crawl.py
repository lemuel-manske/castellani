from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from ..roles import ValueObject
from .archive import ArchiveID, ArchiveStore
from .attempt_id import CaptureAttemptID
from .manifest import CrawlManifestStore, ManifestFinalizationCommand
from .page import CollectionID
from .url import URL, Address, InvalidURL
from .wacz import WACZStore


@dataclass(frozen=True)
class CrawlScope(ValueObject):
    origins: frozenset[str]

    @classmethod
    def from_seed(
        cls,
        seed: str,
        allowed_origins: tuple[str, ...] = (),
    ) -> CrawlScope:
        origins = (Address.of(seed).origin(), *(Address.of(origin).origin() for origin in allowed_origins))

        return cls(frozenset(origins))

    def contains(self, raw_url: str) -> bool:
        try:
            return Address.of(raw_url).origin() in self.origins
        except InvalidURL:
            return False

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, CrawlScope):
            return False

        return self.origins == other.origins


@dataclass(frozen=True)
class StartCrawlCommand(ValueObject):
    archive_id: ArchiveID

    seed_url: URL

    max_depth: int
    max_pages: int

    collection_id: CollectionID | None = None

    allowed_origins: tuple[str, ...] = ()


class CrawlStarter(ABC):
    @abstractmethod
    async def __call__(self, msg: StartCrawlCommand) -> None: ...


class CrawlFinalizer:
    """Writes the immutable crawl manifest and commits its finalization."""

    def __init__(
        self,
        store: CrawlManifestStore,
        archives: ArchiveStore,
        artifacts: WACZStore,
    ) -> None:
        self.store = store
        self.archives = archives
        self.artifacts = artifacts

    async def __call__(self, archive_id: ArchiveID) -> None:
        source = await self.store.get(archive_id)

        if source is None:
            return

        artifact = await self.artifacts.get(
            archive_id,
        )

        await self.store.commit(
            ManifestFinalizationCommand(
                archive_id=archive_id,
                digest=artifact.wacz.digest,
                occurred_at=source.closed_at,
                captured_count=len(source.snapshot_ids),
                failed_count=len(source.failed_page_ids),
            )
        )

        archive = await self.archives.get(archive_id)

        if archive is None:
            raise RuntimeError(f"unknown archive: {archive_id}")

        await self.archives.save(archive.complete_crawl(source.id_))


class HostRateLimiter(ABC):
    @abstractmethod
    async def wait(self, url: URL, attempt_id: CaptureAttemptID) -> None: ...
