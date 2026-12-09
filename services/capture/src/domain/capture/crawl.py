from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from ..roles import ValueObject
from .archive import ArchiveID
from .attempt import CaptureAttemptID
from .page import CollectionID
from .url import URL, InvalidURL


@dataclass(frozen=True)
class CrawlScope(ValueObject):
    origins: frozenset[str]

    @classmethod
    def from_seed(
        cls,
        seed: URL,
        allowed_origins: tuple[str, ...] = (),
    ) -> CrawlScope:
        origins = (seed.origin(), *(URL.of(origin).origin() for origin in allowed_origins))

        return cls(frozenset(origins))

    def contains(self, raw_url: str) -> bool:
        try:
            return URL.of(raw_url).origin() in self.origins
        except InvalidURL:
            return False

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, CrawlScope):
            return False

        return self.origins == other.origins


@dataclass(frozen=True)
class StartCrawlCommand(ValueObject):
    archive_id: ArchiveID

    seed_url: str

    max_depth: int
    max_pages: int

    collection_id: CollectionID | None = None

    allowed_origins: tuple[str, ...] = ()


class CrawlStarter(ABC):
    @abstractmethod
    async def __call__(self, msg: StartCrawlCommand) -> None: ...


class CrawlFinalizer(ABC):
    @abstractmethod
    async def __call__(self, archive_id: ArchiveID) -> None: ...


class HostRateLimiter(ABC):
    @abstractmethod
    async def wait(self, url: URL, attempt_id: CaptureAttemptID) -> None: ...
