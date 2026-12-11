from dataclasses import replace

import pytest

from domain.capture import (
    URL,
    Address,
    CrawlScope,
    DiscoveredPage,
    DiscoveryPlanner,
    DiscoveryStore,
    Task,
)


class Pages(DiscoveryStore):
    def __init__(self) -> None:
        self.pages: dict[URL, DiscoveredPage] = {}

    def find(self, archive_id: str, url: URL) -> DiscoveredPage | None:
        return self.pages.get(url)


@pytest.fixture
def pages() -> Pages:
    return Pages()


@pytest.fixture
def planner(pages: Pages) -> DiscoveryPlanner:
    return DiscoveryPlanner(pages)


@pytest.fixture
def discovered() -> DiscoveredPage:
    address = Address.of("https://example.org/a")

    return DiscoveredPage(address, depth=1)


def test_discovered_page_rejects_negative_depth(discovered: DiscoveredPage) -> None:
    with pytest.raises(ValueError):
        replace(discovered, depth=-1)


def test_planner_admits_new_page(
    planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage,
) -> None:
    plan = planner.plan(task, scope, (discovered,), max_depth=3, admitted=1, maximum=5)

    assert plan.new_pages == (discovered,)


def test_planner_excludes_parent(
    planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
) -> None:
    page = DiscoveredPage(
        Address.of("https://example.org/"),
        depth=1,
    )

    plan = planner.plan(task, scope, (page,), max_depth=3, admitted=1, maximum=5)

    assert plan.new_pages == ()


def test_planner_respects_capacity(
    planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage
) -> None:
    plan = planner.plan(task, scope, (discovered,), max_depth=3, admitted=5, maximum=5)

    assert plan.new_pages == ()


def test_planner_respects_new_page_batch_limit(
    planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage
) -> None:
    plan = planner.plan(
        task, scope, (discovered,), max_depth=3, admitted=1, maximum=5, max_new_pages=0
    )

    assert plan.new_pages == ()


def test_planner_uses_smallest_discovered_depth(
    planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage
) -> None:
    plan = planner.plan(
        task, scope, (replace(discovered, depth=3), discovered), max_depth=3, admitted=1, maximum=5
    )

    assert plan.new_pages == (discovered,)


def test_planner_updates_existing_page_at_shallower_depth(
    planner: DiscoveryPlanner,
    pages: Pages,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage,
) -> None:
    pages.pages[discovered.url_key] = replace(discovered, depth=2)

    plan = planner.plan(task, scope, (discovered,), max_depth=3, admitted=2, maximum=5)

    assert plan.depth_updates == {discovered.url_key: 1}


def test_planner_does_not_update_existing_page_at_same_depth(
    planner: DiscoveryPlanner,
    pages: Pages,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage,
) -> None:
    pages.pages[discovered.url_key] = discovered

    plan = planner.plan(task, scope, (discovered,), max_depth=3, admitted=2, maximum=5)

    assert plan.depth_updates == {}


def test_planner_revisits_outgoing_links_after_depth_improvement(
    planner: DiscoveryPlanner,
    pages: Pages,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage,
) -> None:
    pages.pages[discovered.url_key] = replace(
        discovered, depth=3, outgoing_links=("https://example.org/child",)
    )

    plan = planner.plan(task, scope, (discovered,), max_depth=3, admitted=2, maximum=5)

    child = Address.of("https://example.org/child")
    assert plan.new_pages == (DiscoveredPage(child.url, child, 2),)


def test_planner_respects_depth_update_batch_limit(
    planner: DiscoveryPlanner,
    pages: Pages,
    task: Task,
    scope: CrawlScope,
    discovered: DiscoveredPage,
) -> None:
    pages.pages[discovered.url_key] = replace(discovered, depth=2)

    plan = planner.plan(
        task, scope, (discovered,), max_depth=3, admitted=2, maximum=5, max_depth_updates=0
    )

    assert plan.depth_updates == {}
