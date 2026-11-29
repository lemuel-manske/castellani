from dataclasses import dataclass

from .task import PageTask
from .url_identity import URLIdentity, identify_url, origin_of


class OutOfScopeRedirect(ValueError):
    reason_code = "out-of-scope-redirect"


@dataclass(frozen=True)
class CrawlScope:
    """Origins whose navigation links may be admitted to a run."""

    origins: frozenset[str]

    @classmethod
    def from_seed(
        cls,
        seed_url: str,
        allowed_origins: tuple[str, ...] = (),
    ) -> "CrawlScope":
        return cls(frozenset(origin_of(url) for url in (seed_url, *allowed_origins)))

    def contains(self, url: str) -> bool:
        try:
            return origin_of(url) in self.origins
        except ValueError:
            return False


@dataclass(frozen=True)
class DiscoveredPage:
    """A normalized navigational page discovered one hop from a parent task."""

    identity: URLIdentity
    depth: int

    def __post_init__(self) -> None:
        if self.depth < 0:
            raise ValueError("depth must not be negative")


def identify_discovered_pages(
    parent: PageTask,
    discovered_urls: tuple[str, ...],
    scope: CrawlScope | None = None,
    max_depth: int | None = None,
) -> tuple[DiscoveredPage, ...]:
    """
    Normalize, scope and deduplicate a page's outgoing navigational links.

    Discovery depth is derived from the parent's current minimum depth, not
    from the order in which a worker happened to encounter the URL.
    """

    depth = parent.depth + 1

    if max_depth is not None and depth > max_depth:
        return ()

    discovered: dict[str, DiscoveredPage] = {}

    for url in discovered_urls:
        if scope is not None and not scope.contains(url):
            continue

        try:
            identity = identify_url(url)
        except ValueError:
            continue

        discovered.setdefault(
            identity.url_key,
            DiscoveredPage(identity=identity, depth=depth),
        )

    return tuple(discovered.values())
