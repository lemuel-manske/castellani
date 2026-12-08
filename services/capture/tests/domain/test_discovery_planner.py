from dataclasses import replace

import pytest

from domain.capture import URL, CrawlScope, DiscoveredPage, PageTask
from domain.capture.discovery import DiscoveryPlan, DiscoveryPlanner, DiscoveryStore


@pytest.fixture
def parent() -> PageTask:
    url = URL.of("https://example.org/")

    return PageTask("archive-1", url.cannon_url, url.navigation_url, 0)


def test_admission_respects_remaining_crawl_capacity(parent: PageTask) -> None:
    first = DiscoveredPage(URL.of("https://example.org/a"), 1)
    second = DiscoveredPage(URL.of("https://example.org/b"), 1)

    plan = plan_discovery(parent, (first, second), (), admitted=4, maximum=5)

    assert plan == DiscoveryPlan((first,), {})


def test_full_crawl_still_propagates_shorter_paths(parent: PageTask) -> None:
    child = DiscoveredPage(URL.of("https://example.org/a"), 1)
    known_child = replace(child, depth=4, outgoing_links=("https://example.org/b",))
    descendant = DiscoveredPage(URL.of("https://example.org/b"), 5)

    plan = plan_discovery(parent, (child,), (known_child, descendant), admitted=5, maximum=5)

    assert plan == DiscoveryPlan(
        (), {child.identity.cannon_url: 1, descendant.identity.cannon_url: 2}
    )


def test_shorter_paths_admit_previously_skipped_descendants(parent: PageTask) -> None:
    child = DiscoveredPage(URL.of("https://example.org/a"), 1)
    known_child = replace(child, depth=4, outgoing_links=("https://example.org/b",))
    descendant = DiscoveredPage(URL.of("https://example.org/b"), 2)

    plan = plan_discovery(parent, (child,), (known_child,))

    assert plan == DiscoveryPlan((descendant,), {child.identity.cannon_url: 1})


def test_existing_shortest_paths_do_not_trigger_recapture(parent: PageTask) -> None:
    child = DiscoveredPage(URL.of("https://example.org/a"), 1)

    plan = plan_discovery(parent, (replace(child, depth=3),), (child,))

    assert plan == DiscoveryPlan((), {})


def test_discovery_excludes_the_parent_and_handles_cycles(parent: PageTask) -> None:
    child = DiscoveredPage(URL.of("https://example.org/a"), 1)
    known_child = replace(child, depth=4, outgoing_links=(parent.url, child.identity.fetch_url))
    seed = DiscoveredPage(URL.of(parent.url), 1)

    plan = plan_discovery(parent, (seed, child), (known_child,))

    assert plan == DiscoveryPlan((), {child.identity.cannon_url: 1})


def test_propagation_respects_scope_and_depth_limits(parent: PageTask) -> None:
    child = DiscoveredPage(URL.of("https://example.org/a"), 2)
    known_child = replace(
        child,
        depth=4,
        outgoing_links=("https://example.org/b", "https://elsewhere.test/b", "mailto:a@b"),
    )

    plan = plan_discovery(parent, (child,), (known_child,), max_depth=2)

    assert plan == DiscoveryPlan((), {child.identity.cannon_url: 2})


def test_batch_limits_bound_new_pages_without_exceeding_quota(parent: PageTask) -> None:
    first = DiscoveredPage(URL.of("https://example.org/a"), 1)
    second = DiscoveredPage(URL.of("https://example.org/b"), 1)

    plan = plan_discovery(parent, (first, second), (), max_new_pages=1)

    assert plan == DiscoveryPlan((first,), {})


def test_depth_updates_respect_the_storage_batch_budget(parent: PageTask) -> None:
    first = DiscoveredPage(URL.of("https://example.org/a"), 1)
    second = DiscoveredPage(URL.of("https://example.org/b"), 1)

    plan = plan_discovery(
        parent,
        (first, second),
        (replace(first, depth=4), replace(second, depth=4)),
        max_depth_updates=1,
    )

    assert plan == DiscoveryPlan((), {first.identity.cannon_url: 1})


def test_hash_collisions_are_rejected(parent: PageTask) -> None:
    child = DiscoveredPage(URL.of("https://example.org/a"), 1)
    collision = replace(
        child, identity=replace(child.identity, navigation_url="https://example.org/b")
    )

    with pytest.raises(RuntimeError, match="URL identity hash collision"):
        plan_discovery(parent, (child,), (collision,))


def test_shorter_paths_update_pages_already_in_a_full_batch(parent: PageTask) -> None:
    child = DiscoveredPage(URL.of("https://example.org/a"), 3)
    known_child = replace(child, depth=5)

    plan = plan_discovery(
        parent,
        (child, replace(child, depth=1)),
        (known_child,),
        max_depth_updates=1,
    )

    assert plan == DiscoveryPlan((), {child.identity.cannon_url: 1})


def plan_discovery(
    parent: PageTask,
    discovered: tuple[DiscoveredPage, ...],
    known: tuple[DiscoveredPage, ...],
    admitted: int = 1,
    maximum: int = 10,
    max_depth: int = 10,
    max_new_pages: int = 30,
    max_depth_updates: int = 18,
) -> DiscoveryPlan:
    planner = DiscoveryPlanner(KnownPages(known))

    scope = CrawlScope.from_seed(parent.url)

    return planner.plan(
        parent,
        discovered,
        scope,
        max_depth,
        admitted,
        maximum,
        max_new_pages,
        max_depth_updates,
    )


class KnownPages(DiscoveryStore):
    def __init__(self, pages: tuple[DiscoveredPage, ...]) -> None:
        self.pages = {page.identity.cannon_url: page for page in pages}

    def find(self, archive_id: str, url_key: str) -> DiscoveredPage | None:
        return self.pages.get(url_key)
