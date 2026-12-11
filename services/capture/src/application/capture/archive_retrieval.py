from dataclasses import asdict, dataclass
from datetime import datetime

from domain.capture import (
    Page,
    PageStore,
    SnapshotStore,
)
from utils.types import JSON


@dataclass(frozen=True)
class SnapshotItem:
    archive_id: str
    snapshot_id: str

    captured_at: datetime

    url: str

    def asjson(self) -> JSON:
        return asdict(self)


@dataclass(frozen=True)
class PageListing:
    items: tuple[Page, ...]

    def asjson(self) -> JSON:
        return asdict(self)


class ArchiveRetrieval:
    """Serves archive pages and published WACZ objects from durable sources."""

    def __init__(
        self,
        pages: PageStore,
        snapshots: SnapshotStore,
    ) -> None:
        self.pages = pages
        self.snapshots = snapshots

    async def list_pages(
        self,
        archive_id: str,
        limit: int,
        cursor: str | None,
    ) -> PageListing:
        pages = await self.pages.get_all(archive_id, limit, cursor)

        return PageListing(
            items=tuple(pages),
        )

    async def get_snapshot(
        self,
        archive_id: str,
        snapshot_id: str,
    ) -> SnapshotItem | None:
        snapshot = await self.snapshots.get(archive_id, snapshot_id)

        if snapshot is None:
            return None

        return SnapshotItem(
            archive_id=snapshot.archive_id,
            snapshot_id=snapshot.id_,
            captured_at=snapshot.captured_at,
            url=snapshot.address.navigation_url,
        )
