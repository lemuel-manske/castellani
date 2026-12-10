from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..roles import AggregateRoot
from .archive import ArchiveID
from .crawl import CrawlScope

type CrawlFrontierID = str


@dataclass(frozen=True)
class CrawlFrontier(AggregateRoot):
    id_: CrawlFrontierID

    archive_id: ArchiveID

    scope: CrawlScope

    max_depth: int
    max_pages: int

    admitted_pages: int = 1
    outstanding_pages: int = 1
    completed_pages: int = 0
    failed_pages: int = 0

    closed_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.max_depth < 0 or self.max_pages < 1:
            raise ValueError("frontier limits must allow at least the seed page")

        if (
            min(
                self.admitted_pages,
                self.outstanding_pages,
                self.completed_pages,
                self.failed_pages,
            )
            < 0
        ):
            raise ValueError("frontier page counts must not be negative")

        if self.admitted_pages != (
            self.outstanding_pages + self.completed_pages + self.failed_pages
        ):
            raise ValueError("frontier counts must account for every admitted page")

        if self.admitted_pages > self.max_pages:
            raise ValueError("frontier page limit exceeded")

        if self.closed_at is not None and self.outstanding_pages:
            raise ValueError("a closed frontier cannot have outstanding pages")
