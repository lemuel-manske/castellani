from datetime import UTC, datetime

import pytest
from support.domain import FakePageStore, FakeTaskStore

from domain.capture import Address, CrawlScope, DiscoveryPlanner, Page, Snapshot, Task


async def test_planner_admits_new_page(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=1, maximum=5
    )

    assert len(plan.new_pages) == 1
    assert plan.new_pages[0] == discovered_page


async def test_planner_creates_task_at_next_depth(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=1, maximum=5
    )

    assert len(plan.new_tasks) == 1
    assert plan.new_tasks[0] == Task(task.archive_id, discovered_page.id, 1)


async def test_planner_creates_task_for_known_page(
    discovery_planner: DiscoveryPlanner,
    page_store: FakePageStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    page_store.pages[discovered_page.id] = discovered_page

    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=1, maximum=5
    )

    assert len(plan.new_tasks) == 1
    assert plan.new_tasks[0] == Task(task.archive_id, discovered_page.id, 1)


async def test_planner_does_not_recreate_known_page(
    discovery_planner: DiscoveryPlanner,
    page_store: FakePageStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    page_store.pages[discovered_page.id] = discovered_page

    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=1, maximum=5
    )

    assert not plan.new_pages


async def test_planner_excludes_parent(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
) -> None:
    page = Page(Address.of("https://example.org/"))

    plan = await discovery_planner.plan(task, scope, (page,), max_depth=3, admitted=1, maximum=5)

    assert not plan.new_tasks


async def test_planner_respects_capacity(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=5, maximum=5
    )

    assert not plan.new_tasks


async def test_planner_respects_new_page_batch_limit(
    discovery_planner: DiscoveryPlanner,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=1, maximum=5, max_new_pages=0
    )

    assert not plan.new_tasks


async def test_planner_updates_existing_task_at_shallower_depth(
    discovery_planner: DiscoveryPlanner,
    page_store: FakePageStore,
    task_store: FakeTaskStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    page_store.pages[discovered_page.id] = discovered_page

    task_store.tasks[(task.archive_id, discovered_page.id)] = Task(
        task.archive_id, discovered_page.id, 2
    )

    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5
    )

    assert plan.depth_updates == {discovered_page.id: 1}


async def test_planner_does_not_update_existing_task_at_same_depth(
    discovery_planner: DiscoveryPlanner,
    page_store: FakePageStore,
    task_store: FakeTaskStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    page_store.pages[discovered_page.id] = discovered_page

    task_store.tasks[(task.archive_id, discovered_page.id)] = Task(
        task.archive_id, discovered_page.id, 1
    )

    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5
    )

    assert plan.depth_updates == {}


async def test_planner_revisits_capture_links_after_depth_improvement(
    discovery_planner: DiscoveryPlanner,
    page_store: FakePageStore,
    task_store: FakeTaskStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    page_store.pages[discovered_page.id] = discovered_page

    existing = Task(task.archive_id, discovered_page.id, depth=3)

    snapshot = Snapshot(
        id_="snapshot",
        archive_id=task.archive_id,
        page_id=discovered_page.id,
        attempt_id="attempt",
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        address=discovered_page.address,
        warc_artifact_ids=("warc",),
    )

    completed = existing.start() \
        .complete(snapshot, ("https://example.org/child",))

    task_store.tasks[(task.archive_id, discovered_page.id)] = completed
    task_store.captures[(task.archive_id, discovered_page.id)] = completed.events[0]

    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5
    )

    child = Page(Address.of("https://example.org/child"))

    assert len(plan.new_tasks) == 1
    assert plan.new_tasks[0] == Task(task.archive_id, child.id, 2)


async def test_planner_respects_depth_update_batch_limit(
    discovery_planner: DiscoveryPlanner,
    page_store: FakePageStore,
    task_store: FakeTaskStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    page_store.pages[discovered_page.id] = discovered_page

    task_store.tasks[(task.archive_id, discovered_page.id)] = Task(
        task.archive_id, discovered_page.id, 2
    )

    plan = await discovery_planner.plan(
        task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5, max_depth_updates=0
    )

    assert plan.depth_updates == {}


async def test_planner_rejects_out_of_scope_page(
    discovery_planner: DiscoveryPlanner, task: Task, scope: CrawlScope
) -> None:
    page = Page(Address.of("https://outside.example/"))

    plan = await discovery_planner.plan(task, scope, (page,), max_depth=3, admitted=1, maximum=5)

    assert not plan.new_tasks


async def test_planner_rejects_task_with_missing_page(
    discovery_planner: DiscoveryPlanner,
    task_store: FakeTaskStore,
    task: Task,
    scope: CrawlScope,
    discovered_page: Page,
) -> None:
    task_store.tasks[(task.archive_id, discovered_page.id)] = Task(
        task.archive_id, discovered_page.id, 2
    )

    with pytest.raises(RuntimeError, match="existing task references a missing page"):
        await discovery_planner.plan(
            task, scope, (discovered_page,), max_depth=3, admitted=2, maximum=5
        )
