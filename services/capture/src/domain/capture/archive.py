from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime

from utils.io import collect

from ..roles import Databag, ValueObject
from .capture import ArtifactReference


class InvalidArchiveCursor(ValueError):
    """Raised when an invalid cursor is used for archive page listing."""


class InvalidPageLimit(ValueError):
    """Raised when a page listing limit is outside the supported range."""


class WACZRangeNotSatisfiable(ValueError):
    """Raised when a requested range cannot be satisfied by the WACZ object."""

    def __init__(self, content_length: int) -> None:
        self.content_length = content_length


@dataclass(frozen=True)
class ArchivePage(Databag):
    url: str
    status: str
    snapshot_id: str | None = None
    error_code: str | None = None
    captured_at: float | None = None
    min_depth: int = 0
    outcome_code: str | None = None
    missing_resources: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageListing(Databag):
    items: tuple[ArchivePage, ...]
    next_cursor: str | None = None


@dataclass(frozen=True)
class SnapshotReference(ValueObject):
    archive_id: str
    snapshot_id: str
    url: str
    final_url: str
    captured_at: float
    content_type: str | None = None


@dataclass(frozen=True)
class WACZObject(Databag):
    content_length: int
    fingerprint: str
    partial: bool
    body: AsyncIterator[bytes] | None
    last_modified: datetime | None

    start: int | None = None
    end: int | None = None

    async def consume(self) -> bytes:
        return await collect(self.body)


class ArchiveCatalogStore(ABC):
    @abstractmethod
    async def list_pages(
        self,
        archive_id: str,
        limit: int,
        cursor: str | None,
    ) -> PageListing: ...

    @abstractmethod
    async def read_snapshot(
        self,
        archive_id: str,
        snapshot_id: str,
    ) -> SnapshotReference | None: ...

    @abstractmethod
    async def read_package(self, archive_id: str) -> ArtifactReference | None: ...


class WACZArtifactsStore(ABC):
    @abstractmethod
    async def read_wacz(
        self,
        reference: ArtifactReference,
        range_: tuple[int, int | None] | None,
        fingerprint: str | None = None,
        metadata_only: bool = False,
    ) -> WACZObject: ...
