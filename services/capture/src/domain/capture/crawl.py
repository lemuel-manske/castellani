from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace

from ..roles import DomainState, Entity, ValueObject
from .url import URL

ADMISSION_OPEN = "OPEN"
ADMISSION_CLOSED = "CLOSED"

MANIFEST_PENDING = "PENDING"
MANIFEST_PUBLISHED = "PUBLISHED"


class CrawlMissing(RuntimeError):
    """Raised when a crawl run that must exist cannot be found."""


@dataclass(frozen=True)
class Crawl(Entity):
    """A crawl whose archive identity persists across its lifecycle states."""

    archive_id: str
    seed_url: str
    max_depth: int
    max_pages: int
    collection_id: str | None = None
    allowed_origins: tuple[str, ...] = ()
    auth_generation: int | None = None
    normalizer_version: str | None = None

    def __post_init__(self) -> None:
        if self.max_depth < 0 or self.max_pages < 1:
            raise ValueError("crawl limits must allow at least the seed page")

    @property
    def scope(self) -> CrawlScope:
        return CrawlScope.from_seed(self.seed_url, self.allowed_origins)

    def start(self, occurred_at: float) -> StartedCrawl:
        return StartedCrawl(
            archive_id=self.archive_id,
            seed_url=self.seed_url,
            max_depth=self.max_depth,
            max_pages=self.max_pages,
            admitted_pages=1,
            outstanding_pages=1,
            completed_pages=0,
            failed_pages=0,
            created_at=occurred_at,
            allowed_origins=self.allowed_origins,
            collection_id=self.collection_id,
            normalizer_version=self.normalizer_version,
            auth_generation=self.auth_generation,
        )


@dataclass(frozen=True, kw_only=True)
class StartedCrawl(Crawl, DomainState):
    admitted_pages: int
    outstanding_pages: int
    completed_pages: int
    failed_pages: int
    created_at: float

    def __post_init__(self) -> None:
        super().__post_init__()

        if self.outstanding_pages < 1:
            raise ValueError("a started crawl must have outstanding pages")

        if self.completed_pages < 0 or self.failed_pages < 0:
            raise ValueError("crawl counters must not be negative")

        if self.admitted_pages != (
            self.outstanding_pages + self.completed_pages + self.failed_pages
        ):
            raise ValueError("crawl counters do not account for every admitted page")

        if self.admitted_pages > self.max_pages:
            raise ValueError("crawl page quota exceeded")

    def admit(self, pages: tuple[DiscoveredPage, ...]) -> StartedCrawl:
        count = len(pages)

        if self.admitted_pages + count > self.max_pages:
            raise ValueError("crawl page quota exceeded")

        if not pages:
            return self

        return replace(
            self,
            admitted_pages=self.admitted_pages + count,
            outstanding_pages=self.outstanding_pages + count,
        )

    def page_completed(self, occurred_at: float) -> StartedCrawl | ClosedCrawl:
        c = self.completed_pages + 1
        f = self.failed_pages

        if self.outstanding_pages > 1:
            return replace(
                self,
                outstanding_pages=self.outstanding_pages - 1,
                completed_pages=c,
                failed_pages=f,
            )

        return ClosedCrawl(
            archive_id=self.archive_id,
            seed_url=self.seed_url,
            max_depth=self.max_depth,
            max_pages=self.max_pages,
            admitted_pages=self.admitted_pages,
            completed_pages=c,
            failed_pages=f,
            created_at=self.created_at,
            closed_at=occurred_at,
            allowed_origins=self.allowed_origins,
            collection_id=self.collection_id,
            normalizer_version=self.normalizer_version,
            auth_generation=self.auth_generation,
        )

    def page_failed(self, occurred_at: float) -> StartedCrawl | ClosedCrawl:
        c = self.completed_pages
        f = self.failed_pages + 1

        if self.outstanding_pages > 1:
            return replace(
                self,
                outstanding_pages=self.outstanding_pages - 1,
                completed_pages=c,
                failed_pages=f,
            )

        return ClosedCrawl(
            archive_id=self.archive_id,
            seed_url=self.seed_url,
            max_depth=self.max_depth,
            max_pages=self.max_pages,
            admitted_pages=self.admitted_pages,
            completed_pages=c,
            failed_pages=f,
            created_at=self.created_at,
            closed_at=occurred_at,
            allowed_origins=self.allowed_origins,
            collection_id=self.collection_id,
            normalizer_version=self.normalizer_version,
            auth_generation=self.auth_generation,
        )


@dataclass(frozen=True, kw_only=True)
class ClosedCrawl(Crawl, DomainState):
    admitted_pages: int
    completed_pages: int
    failed_pages: int
    created_at: float
    closed_at: float
    outstanding_pages: int = field(default=0, init=False)
    manifest_status: str = field(default=MANIFEST_PENDING, init=False)

    def __post_init__(self) -> None:
        super().__post_init__()

        if self.completed_pages < 0 or self.failed_pages < 0:
            raise ValueError("crawl counters must not be negative")

        if self.admitted_pages != self.completed_pages + self.failed_pages:
            raise ValueError("a closed crawl must account for every admitted page")

        if not 1 <= self.admitted_pages <= self.max_pages:
            raise ValueError("invalid closed crawl limits or page count")


class CrawlStarterStore(ABC):
    @abstractmethod
    async def __call__(self, crawl: Crawl) -> None: ...


class OutOfScopeRedirect(ValueError):
    reason_code = "out-of-scope-redirect"


@dataclass(frozen=True)
class CrawlScope(ValueObject):
    """Origins whose navigation links may be admitted to a run."""

    origins: frozenset[str]

    @classmethod
    def from_seed(
        cls,
        seed_url: str,
        allowed_origins: tuple[str, ...] = (),
    ) -> CrawlScope:
        return cls(frozenset(URL.of(url).origin() for url in (seed_url, *allowed_origins)))

    def contains(self, url: str) -> bool:
        try:
            return URL.of(url).origin() in self.origins
        except ValueError:
            return False

    def filter_links(self, urls: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(url for url in urls if self.contains(url)))

    def validate_navigation(
        self,
        final_url: str | None,
        redirect_chain: tuple[str, ...] = (),
    ) -> None:
        visited_urls = (final_url, *redirect_chain)

        if not all(self.contains(url) for url in visited_urls if url is not None):
            raise OutOfScopeRedirect("capture reached a URL outside the run scope")


@dataclass(frozen=True)
class DiscoveredPage(ValueObject):
    """A normalized navigational page discovered one hop from a parent task."""

    identity: URL
    depth: int
    outgoing_links: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.depth < 0:
            raise ValueError("depth must not be negative")


class DiscoveryStore(ABC):
    @abstractmethod
    def find(self, archive_id: str, url_key: str) -> DiscoveredPage | None: ...
