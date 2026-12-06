from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime

from utils.io import collect


class InvalidArchiveCursor(ValueError):
    """Raised when an invalid cursor is used for archive page listing."""


class InvalidPageLimit(ValueError):
    """Raised when a page listing limit is outside the supported range."""


class WACZRangeNotSatisfiable(ValueError):
    """Raised when a requested range cannot be satisfied by the WACZ object."""

    def __init__(self, content_length: int) -> None:
        self.content_length = content_length


@dataclass(frozen=True)
class ArchivePage:
    url: str
    status: str
    snapshot_id: str | None = None
    error_code: str | None = None
    captured_at: str | None = None
    min_depth: int = 0
    outcome_code: str | None = None
    missing_resources: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageListing:
    items: tuple[ArchivePage, ...]
    next_cursor: str | None = None


@dataclass(frozen=True)
class SnapshotReference:
    archive_id: str
    snapshot_id: str
    url: str
    final_url: str
    captured_at: str
    content_type: str | None = None


@dataclass(frozen=True)
class WACZObject:
    content_length: int
    fingerprint: str
    partial: bool
    body: AsyncIterator[bytes] | None
    last_modified: datetime | None

    start: int | None = None
    end: int | None = None

    async def consume(self) -> bytes:
        return await collect(self.body)
