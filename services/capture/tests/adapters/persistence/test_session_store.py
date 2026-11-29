import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from support.fn import claim_outbox_message

from application.capture.archive_retrieval import ArchiveRetrieval
from contracts.messages import CAPTURE_PAGE_EVENT
from domain.capture import (
    ArtifactReference,
    AuthWait,
    AuthWaitPage,
    CaptureOutcome,
    PageCapture,
    StartCrawl,
    identify_url,
)
from domain.login import (
    AuthProfileReference,
    AuthSession,
    DuplicateSessionRequest,
    SessionConflict,
    SessionStatus,
)
from ports.capture import CrawlStarter, OutboxRepository, TaskRepository
from ports.login import SessionStore

pytestmark = pytest.mark.integration


async def test_get_returns_the_created_session(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )

    await session_store.create(session, "request-1", "fingerprint-1")

    assert await session_store.get("session-1") == session


async def test_get_returns_none_for_an_unknown_session(
    session_store: SessionStore,
) -> None:
    assert await session_store.get("missing") is None


async def test_find_by_request_returns_the_created_session_id(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )

    await session_store.create(session, "request-1", "fingerprint-1")

    assert await session_store.find_by_request("request-1", "fingerprint-1") == "session-1"


async def test_find_by_request_returns_none_for_an_unknown_key(
    session_store: SessionStore,
) -> None:
    assert await session_store.find_by_request("missing", "fingerprint-1") is None


async def test_find_by_request_rejects_a_different_fingerprint(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )

    await session_store.create(session, "request-1", "fingerprint-1")

    with pytest.raises(SessionConflict):
        await session_store.find_by_request("request-1", "fingerprint-2")


async def test_create_rejects_a_duplicate_request(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )

    await session_store.create(session, "request-1", "fingerprint-1")

    with pytest.raises(DuplicateSessionRequest):
        await session_store.create(session, "request-1", "fingerprint-1")


async def test_save_updates_the_session(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )
    await session_store.create(session, "request-1", "fingerprint-1")
    updated = replace(
        session,
        status=SessionStatus.ACTIVE,
        version=2,
        vnc_origin="https://vnc.example.org",
    )

    await session_store.save(updated)

    assert await session_store.get("session-1") == updated


async def test_save_rejects_a_stale_version(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )
    await session_store.create(session, "request-1", "fingerprint-1")
    stale = replace(session, status=SessionStatus.ACTIVE, version=3)

    with pytest.raises(SessionConflict):
        await session_store.save(stale)


async def test_reserve_generation_requires_an_archive_run(
    session_store: SessionStore,
) -> None:
    with pytest.raises(SessionConflict):
        await session_store.reserve_generation("archive-1")


async def test_reserve_generation_increments_the_generation(
    crawl_starter: CrawlStarter,
    session_store: SessionStore,
) -> None:
    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    assert await session_store.reserve_generation("archive-1") == 1


async def test_reserve_generation_advances_a_previous_reservation(
    crawl_starter: CrawlStarter,
    session_store: SessionStore,
) -> None:
    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )
    await session_store.reserve_generation("archive-1")

    assert await session_store.reserve_generation("archive-1") == 2


async def test_load_profile_reference_returns_none_before_a_profile_is_set(
    crawl_starter: CrawlStarter,
    session_store: SessionStore,
) -> None:
    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    assert await session_store.load_profile_reference("archive-1") is None


async def test_set_profile_publishes_a_profile_reference(
    crawl_starter: CrawlStarter,
    session_store: SessionStore,
) -> None:
    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )
    generation = await session_store.reserve_generation("archive-1")

    await session_store.set_profile("archive-1", generation, "profiles/profile-1.json")

    assert await session_store.load_profile_reference("archive-1") == AuthProfileReference(
        generation=1,
        key="profiles/profile-1.json",
    )


async def test_reactivate_waiting_tasks_requeues_after_a_new_generation(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    session_store: SessionStore,
) -> None:
    seed_url = "https://example.org/"
    identity = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=1,
        )
    )

    claim = await task_repository.claim("archive-1", identity.url_key)

    assert claim is not None

    await task_repository.wait_for_auth(claim, 0, "auth_rejected", "auth rejected")
    generation = await session_store.reserve_generation("archive-1")

    await session_store.set_profile("archive-1", generation, "profiles/profile-1.json")
    await session_store.reactivate_waiting_tasks("archive-1", generation)

    assert await session_store.load_profile_reference("archive-1") == AuthProfileReference(
        generation=generation,
        key="profiles/profile-1.json",
    )
    assert await task_repository.claim("archive-1", identity.url_key) is not None


async def test_renewal_requeues_only_blocked_pages_and_keeps_completed_work(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    session_store: SessionStore,
    outbox_repository: OutboxRepository,
    archive_retrieval: ArchiveRetrieval,
) -> None:
    seed_url = "https://example.org/"
    discovered_url = "https://example.org/next"
    seed = identify_url(seed_url)
    discovered = identify_url(discovered_url)

    await crawl_starter(
        StartCrawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=2,
        )
    )

    seed_claim = await task_repository.claim("archive-1", seed.url_key)

    assert seed_claim is not None

    await task_repository.admit_discovered(seed_claim, (discovered_url,))

    await task_repository.complete(
        CaptureOutcome(
            archive_id="archive-1",
            url_key=seed.url_key,
            attempt_id=seed_claim.attempt_id,
            fence=seed_claim.fence,
            snapshot_id="snapshot-seed",
            capture=PageCapture(
                requested_url=seed.navigation_url,
                final_url=seed.navigation_url,
                redirect_chain=(),
                status_code=None,
                content_type=None,
                title="seed",
                captured_at=datetime(2027, 1, 15, 8, tzinfo=UTC),
                discovered_urls=(),
            ),
            warc_artifacts=(
                ArtifactReference(
                    bucket="warcs",
                    key="warcs/seed.warc.gz",
                    sha256="0" * 64,
                    size_bytes=1,
                ),
            ),
        )
    )

    discovered_claim = await task_repository.claim("archive-1", discovered.url_key)

    assert discovered_claim is not None

    await task_repository.wait_for_auth(
        discovered_claim,
        0,
        "auth_rejected",
        "authentication was rejected or expired (HTTP 401)",
    )

    assert await archive_retrieval.read_auth_wait("archive-1") == AuthWait(
        archive_id="archive-1",
        seed_url=seed_url,
        auth_generation=0,
        pages=(
            AuthWaitPage(
                url=discovered.navigation_url,
                reason_code="auth_rejected",
            ),
        ),
    )

    await drain_outbox(outbox_repository)

    generation = await session_store.reserve_generation("archive-1")

    await session_store.set_profile("archive-1", generation, "profiles/profile-1.json")
    await session_store.reactivate_waiting_tasks("archive-1", generation)

    assert await archive_retrieval.read_auth_wait("archive-1") is None

    pages = await archive_retrieval.list_pages("archive-1", 10, None)
    pages = {page.url: page for page in pages.items}

    assert pages[seed.navigation_url].status == "CAPTURED"
    assert pages[seed.navigation_url].snapshot_id == "snapshot-seed"
    assert pages[discovered.navigation_url].snapshot_id is None

    message = await claim_outbox_message(outbox_repository, CAPTURE_PAGE_EVENT)

    assert json.loads(message.envelope)["payload"]["urlKey"] == discovered.url_key
    assert await outbox_repository.claim(60.0) is None
    assert await task_repository.claim("archive-1", discovered.url_key) is not None


async def test_reconcile_abandoned_fails_a_session_owned_by_another_manager(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )
    await session_store.create(session, "request-1", "fingerprint-1")

    await session_store.reconcile_abandoned("manager-2")

    assert await session_store.get("session-1") == replace(
        session,
        status=SessionStatus.FAILED,
        version=2,
        failure_reason="login manager restarted",
    )


async def test_reconcile_abandoned_keeps_an_owned_session(
    session_store: SessionStore,
) -> None:
    session = AuthSession(
        session_id="session-1",
        archive_id="archive-1",
        target_url="https://example.org/login",
        status=SessionStatus.CREATED,
        expires_at="2099-01-01T00:00:00Z",
        manager_id="manager-1",
        version=1,
    )
    await session_store.create(session, "request-1", "fingerprint-1")

    await session_store.reconcile_abandoned("manager-1")

    assert await session_store.get("session-1") == session


async def drain_outbox(outbox_repository: OutboxRepository) -> None:
    while True:
        message = await outbox_repository.claim(60.0)

        if message is None:
            return

        await outbox_repository.confirm(message)
