from dataclasses import replace

import pytest
from support.domain import FakeDiscoveryStore

from domain.capture import (
    Address,
    CrawlScope,
    DiscoveredPage,
    DiscoveryPlanner,
    Task,
)


def test_discovered_page_rejects_negative_depth(discovered_page: DiscoveredPage) -> None:
    with pytest.raises(ValueError):
        replace(discovered_page, depth=-1)


def test_planner_admits_new_page(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    plan = discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=1, maximum=5
    )

    assert plan.new_pages == (discovered_page,)


def test_planner_excludes_parent(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
) -> None:
    page = DiscoveredPage(
        Address.of("https://example.org/"),
        depth=1,
    )

    plan = discovery_planner.plan(task, scope, (page,), max_depth=3, admitted=1, maximum=5)

    assert plan.new_pages == ()


def test_planner_respects_capacity(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    plan = discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=5, maximum=5
    )

    assert plan.new_pages == ()


def test_planner_respects_new_page_batch_limit(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    plan = discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=1, maximum=5, max_new_pages=0
    )

    assert plan.new_pages == ()


def test_planner_uses_smallest_discovered_depth(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    plan = discovery_planner.plan(
        task,
        scope,
        (replace(discovered_page, depth=3), discovered_page),
        max_depth=3,
        admitted=1,
        maximum=5,
    )

    assert plan.new_pages == (discovered_page,)


def test_planner_updates_existing_page_at_shallower_depth(
    discovery_planner: DiscoveryPlanner,
    discovery_store: FakeDiscoveryStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    discovery_store.pages[discovered_page.url_key] = replace(discovered_page, depth=2)

    plan = discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5
    )

    assert plan.depth_updates == {discovered_page.url_key: 1}


def test_planner_does_not_update_existing_page_at_same_depth(
    discovery_planner: DiscoveryPlanner,
    discovery_store: FakeDiscoveryStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    discovery_store.pages[discovered_page.url_key] = discovered_page

    plan = discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5
    )

    assert plan.depth_updates == {}


def test_planner_revisits_outgoing_links_after_depth_improvement(
    discovery_planner: DiscoveryPlanner,
    discovery_store: FakeDiscoveryStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    discovery_store.pages[discovered_page.url_key] = replace(
        discovered_page, depth=3, outgoing_links=("https://example.org/child",)
    )

    plan = discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5
    )

    child = Address.of("https://example.org/child")

    assert plan.new_pages == (DiscoveredPage(child, 2),)


def test_planner_respects_depth_update_batch_limit(
    discovery_planner: DiscoveryPlanner,
    discovery_store: FakeDiscoveryStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: DiscoveredPage,
) -> None:
    discovery_store.pages[discovered_page.url_key] = replace(discovered_page, depth=2)

    plan = discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5, max_depth_updates=0
    )

    assert plan.depth_updates == {}
