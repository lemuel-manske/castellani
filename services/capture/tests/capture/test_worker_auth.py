from pathlib import Path

import pytest
from crawler.results import AuthRejected
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3 import S3ArtifactStore
from application.capture.archive_retrieval import ArchiveRetrieval
from capture.worker.runner import CaptureExecutor, ConcreteCaptureWorker
from domain.capture import (
    AUTH_WAIT_STATUS,
    ArchivePage,
    AuthContext,
    AuthWait,
    AuthWaitPage,
    PageListing,
    StartCrawl,
    URLIdentity,
    identify_url,
)
from ports.capture import (
    AuthContextStore,
    CaptureAllocator,
    CrawlStarter,
    TaskRepository,
)
from ports.login import AuthProfileStore, SessionStore
from ports.worker import ArtifactStore, CaptureArtifact

pytestmark = pytest.mark.integration


class RejectingExecutor(CaptureExecutor):
    def __init__(self) -> None:
        self.auth_contexts: list[AuthContext] = []

    async def execute(
        self,
        url: str,
        output_dir: Path,
        auth_context: AuthContext,
    ) -> CaptureArtifact:
        del url, output_dir

        self.auth_contexts.append(auth_context)

        raise AuthRejected(401)


def new_worker(
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    artifacts: ArtifactStore,
    auth_contexts: AuthContextStore,
    executor: RejectingExecutor,
    errors: list[Exception],
) -> ConcreteCaptureWorker:
    async def on_error(error: Exception) -> None:
        errors.append(error)

    worker = ConcreteCaptureWorker(
        task_repository=task_repository,
        capture_allocator=capture_allocator,
        artifacts=artifacts,
        auth_contexts=auth_contexts,
        on_error=on_error,
    )

    worker.executor = executor

    return worker


async def seed_crawl_with_discovered_page(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    archive_id: str,
    seed_url: str,
    discovered_url: str,
) -> tuple[URLIdentity, URLIdentity]:
    seed = identify_url(seed_url)
    discovered = identify_url(discovered_url)

    await crawl_starter(
        StartCrawl(
            archive_id=archive_id,
            seed_url=seed_url,
            max_depth=1,
            max_pages=2,
        )
    )

    claim = await task_repository.claim(archive_id, seed.url_key)

    assert claim is not None

    await task_repository.admit_discovered(claim, (discovered_url,))
    await task_repository.release(claim)

    return seed, discovered


def pages_by_url(listing: PageListing) -> dict[str, ArchivePage]:
    return {page.url: page for page in listing.items}


async def test_auth_rejection_blocks_only_the_claim(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    auth_contexts: AuthContextStore,
    archive_retrieval: ArchiveRetrieval,
    s3: S3Client,
    tmp_path: Path,
) -> None:
    archive_id = "archive-1"
    seed_url = "https://example.org/"

    seed, discovered = await seed_crawl_with_discovered_page(
        crawl_starter,
        task_repository,
        archive_id,
        seed_url,
        "https://example.org/public",
    )

    artifacts = S3ArtifactStore(s3, tmp_path)
    executor = RejectingExecutor()
    errors: list[Exception] = []

    worker = new_worker(
        task_repository,
        capture_allocator,
        artifacts,
        auth_contexts,
        executor,
        errors,
    )

    assert await worker(archive_id, seed.url_key)

    assert await task_repository.claim(archive_id, seed.url_key) is None
    assert await task_repository.claim(archive_id, discovered.url_key) is not None

    assert await archive_retrieval.read_auth_wait(archive_id) == AuthWait(
        archive_id=archive_id,
        seed_url=seed_url,
        auth_generation=0,
        pages=(AuthWaitPage(url=seed.navigation_url, reason_code="auth_rejected"),),
    )

    pages = pages_by_url(await archive_retrieval.list_pages(archive_id, 10, None))

    assert pages[seed.navigation_url].status == AUTH_WAIT_STATUS
    assert pages[seed.navigation_url].snapshot_id is None

    assert not any(tmp_path.iterdir())

    assert executor.auth_contexts == [AuthContext(generation=0)]

    assert len(errors) == 1
    assert isinstance(errors[0], AuthRejected)

    reservation = await capture_allocator.reserve("capacity-probe")

    assert reservation is not None

    await capture_allocator.release(reservation)


async def test_auth_rejection_uses_the_loaded_generation(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    auth_contexts: AuthContextStore,
    auth_profile_store: AuthProfileStore,
    session_store: SessionStore,
    archive_retrieval: ArchiveRetrieval,
    s3: S3Client,
    tmp_path: Path,
) -> None:
    archive_id = "archive-2"
    seed_url = "https://example.org/"
    seed = identify_url(seed_url)

    await crawl_starter(
        StartCrawl(
            archive_id=archive_id,
            seed_url=seed_url,
            max_depth=1,
            max_pages=1,
        )
    )

    generation = await session_store.reserve_generation(archive_id)

    auth_state = {"marker": "profile-2"}
    key = await auth_profile_store.save(archive_id, generation, auth_state)

    await session_store.set_profile(archive_id, generation, key)

    artifacts = S3ArtifactStore(s3, tmp_path)
    executor = RejectingExecutor()
    errors: list[Exception] = []

    worker = new_worker(
        task_repository,
        capture_allocator,
        artifacts,
        auth_contexts,
        executor,
        errors,
    )

    assert await worker(archive_id, seed.url_key)

    assert executor.auth_contexts == [AuthContext(generation=generation, storage_state=auth_state)]

    assert await archive_retrieval.read_auth_wait(archive_id) == AuthWait(
        archive_id=archive_id,
        seed_url=seed_url,
        auth_generation=generation,
        pages=(AuthWaitPage(url=seed.navigation_url, reason_code="auth_rejected"),),
    )

    assert not any(tmp_path.iterdir())

    assert len(errors) == 1
    assert isinstance(errors[0], AuthRejected)
