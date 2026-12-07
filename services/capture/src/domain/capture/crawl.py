from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..roles import Command, ValueObject
from .url import URL

ADMISSION_OPEN = "OPEN"
ADMISSION_CLOSED = "CLOSED"

MANIFEST_PENDING = "PENDING"
MANIFEST_PUBLISHED = "PUBLISHED"


class CaptureRunMissing(RuntimeError):
    """Raised when a crawl run that must exist cannot be found."""


@dataclass(frozen=True)
class StartCrawl(Command):
    archive_id: str
    seed_url: str
    max_depth: int
    max_pages: int
    collection_id: str | None = None
    allowed_origins: tuple[str, ...] = ()
    auth_generation: int | None = None
    normalizer_version: str | None = None


class CrawlStarterStore(ABC):
    @abstractmethod
    async def __call__(self, start: StartCrawl) -> None: ...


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
    ) -> "CrawlScope":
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
