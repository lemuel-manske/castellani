from dataclasses import dataclass
from datetime import datetime

from domain.capture import (
    PageStore,
    SnapshotID,
    SnapshotStore,
    TaskStatus,
    TaskStore,
)


@dataclass(frozen=True)
class SnapshotItem:
    archive_id: str
    snapshot_id: str

    captured_at: datetime

    url: str


@dataclass(frozen=True)
class PageItem:
    url: str
    status: TaskStatus
    snapshot_id: SnapshotID | None = None
    captured_at: datetime | None = None
    error_code: str | None = None
    missing_resources: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageListing:
    items: tuple[PageItem, ...]
    next_cursor: str | None = None


class MissingTaskError(RuntimeError):
    ...


class ArchiveRetrieval:
    """Serves archive pages and published WACZ objects from durable sources."""

    def __init__(
        self,
        pages: PageStore,
        tasks: TaskStore,
        snapshots: SnapshotStore,
    ) -> None:
        self.pages = pages
        self.tasks = tasks
        self.snapshots = snapshots

    async def list_pages(
        self,
        archive_id: str,
        limit: int,
        cursor: str | None,
    ) -> PageListing:
        batch = await self.pages.get_all(archive_id, limit, cursor)

        items: list[PageItem] = []

        for page in batch.pages:
            task = await self.tasks.find_by_page(archive_id, page.id_)

            if task is None:
                raise MissingTaskError()

            snapshot = await self.snapshots.find_by_page(archive_id, page.id_)

            items.append(
                PageItem(
                    url=page.address.navigation_url,
                    status=task.status,
                    error_code=task.error_code,
                    snapshot_id=snapshot.id_ if snapshot is not None else None,
                    captured_at=snapshot.captured_at if snapshot is not None else None,
                    missing_resources=snapshot.missing_resources if snapshot is not None else (),
                )
            )

        return PageListing(
            items=tuple(items),
            next_cursor=batch.next_cursor,
        )

    async def get_snapshot(
        self,
        archive_id: str,
        snapshot_id: str,
    ) -> SnapshotItem | None:
        snapshot = await self.snapshots.find(archive_id, snapshot_id)

        if snapshot is None:
            return None

        return SnapshotItem(
            archive_id=snapshot.archive_id,
            snapshot_id=snapshot.id_,
            captured_at=snapshot.captured_at,
            url=snapshot.address.navigation_url,
        )
