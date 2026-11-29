from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from crawler.results import AuthRejected
from mypy_boto3_s3.client import S3Client
from support.clock import SimpleClock

import capture.worker.runner as runner
from adapters.artifacts.s3 import S3ArtifactStore
from application.capture.archive_retrieval import ArchiveRetrieval
from capture.worker.runner import CaptureExecutor, ConcreteCaptureWorker
from domain.capture import (
    AUTH_WAIT_STATUS,
    ArchivePage,
    AuthContext,
    AuthWait,
    AuthWaitPage,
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
from ports.worker import CaptureArtifact

pytestmark = pytest.mark.integration


@pytest.fixture
def worker_clock(monkeypatch: pytest.MonkeyPatch, clock: SimpleClock) -> SimpleClock:
    monkeypatch.setattr(runner, "time", SimpleNamespace(time=clock))

    return clock


class RejectingExecutor(CaptureExecutor):
    def __init__(self) -> None:
        super().__init__()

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


async def test_auth_rejection_blocks_only_the_claim(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    auth_contexts: AuthContextStore,
    archive_retrieval: ArchiveRetrieval,
    worker_clock: SimpleClock,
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

    assert await worker(archive_id, seed.url_key)
    assert await task_repository.claim(archive_id, seed.url_key) is None
    assert await blocked_state(
        archive_id,
        seed,
        discovered,
        seed_url,
        task_repository,
        capture_allocator,
        archive_retrieval,
        executor,
        errors,
        tmp_path,
    ) == BlockedState(
        discovered_claimable=True,
        auth_wait=AuthWait(
            archive_id=archive_id,
            seed_url=seed_url,
            auth_generation=0,
            pages=(AuthWaitPage(url=seed.navigation_url, reason_code="auth_rejected"),),
        ),
        seed_page=ArchivePage(
            url=seed.navigation_url,
            status=AUTH_WAIT_STATUS,
            error_code="auth_rejected",
        ),
        auth_contexts=(AuthContext(generation=0),),
        errors=(AuthRejected,),
        attempt_directories=(),
        capacity_available=True,
    )


async def test_auth_rejection_uses_the_loaded_generation(
    crawl_starter: CrawlStarter,
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    auth_contexts: AuthContextStore,
    auth_profile_store: AuthProfileStore,
    session_store: SessionStore,
    archive_retrieval: ArchiveRetrieval,
    worker_clock: SimpleClock,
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

    async def on_error(error: Exception) -> None:
        return None

    worker = ConcreteCaptureWorker(
        task_repository=task_repository,
        capture_allocator=capture_allocator,
        artifacts=artifacts,
        auth_contexts=auth_contexts,
        on_error=on_error,
    )

    worker.executor = executor

    assert await worker(archive_id, seed.url_key)
    assert executor.auth_contexts == [AuthContext(generation=generation, storage_state=auth_state)]
    assert await archive_retrieval.read_auth_wait(archive_id) == AuthWait(
        archive_id=archive_id,
        seed_url=seed_url,
        auth_generation=generation,
        pages=(AuthWaitPage(url=seed.navigation_url, reason_code="auth_rejected"),),
    )


@dataclass(frozen=True)
class BlockedState:
    discovered_claimable: bool
    auth_wait: AuthWait | None
    seed_page: ArchivePage
    auth_contexts: tuple[AuthContext, ...]
    errors: tuple[type[Exception], ...]
    attempt_directories: tuple[str, ...]
    capacity_available: bool


async def blocked_state(
    archive_id: str,
    seed: URLIdentity,
    discovered: URLIdentity,
    seed_url: str,
    task_repository: TaskRepository,
    capture_allocator: CaptureAllocator,
    archive_retrieval: ArchiveRetrieval,
    executor: RejectingExecutor,
    errors: list[Exception],
    tmp_path: Path,
) -> BlockedState:
    reservation = await capture_allocator.reserve("capacity-probe")

    if reservation is not None:
        await capture_allocator.release(reservation)

    pages = {
        page.url: page for page in (await archive_retrieval.list_pages(archive_id, 10, None)).items
    }

    return BlockedState(
        discovered_claimable=await task_repository.claim(archive_id, discovered.url_key)
        is not None,
        auth_wait=await archive_retrieval.read_auth_wait(archive_id),
        seed_page=pages[seed.navigation_url],
        auth_contexts=tuple(executor.auth_contexts),
        errors=tuple(type(error) for error in errors),
        attempt_directories=tuple(path.name for path in tmp_path.iterdir()),
        capacity_available=reservation is not None,
    )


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
