import time
from pathlib import Path

from crawler.results import AuthRejected

from capture.worker.runner import CaptureExecutor, ConcreteCaptureWorker
from domain.capture import (
    ArtifactReference,
    AuthContext,
    CaptureOutcome,
    CaptureReservation,
    PageTask,
    TaskClaim,
)
from ports.capture import AuthContextStore, CaptureAllocator, TaskRepository
from ports.worker import ArtifactStore, CaptureArtifact


class FakeTaskRepository(TaskRepository):
    def __init__(self, claim: TaskClaim) -> None:
        self.claim_to_return = claim
        self.wait_calls: list[tuple[TaskClaim, int, str, str]] = []
        self.completed: list[CaptureOutcome] = []
        self.failed: list[tuple[TaskClaim, str, str]] = []
        self.released: list[TaskClaim] = []
        self.discovered: list[tuple[TaskClaim, tuple[str, ...]]] = []

    async def claim(self, archive_id: str, url_key: str) -> TaskClaim | None:
        return self.claim_to_return

    async def renew(self, claim: TaskClaim) -> TaskClaim:
        return claim

    async def complete(self, outcome: CaptureOutcome) -> None:
        self.completed.append(outcome)

    async def fail(self, claim: TaskClaim, reason_code: str, message: str) -> None:
        self.failed.append((claim, reason_code, message))

    async def wait_for_auth(
        self,
        claim: TaskClaim,
        generation: int,
        reason_code: str,
        message: str,
    ) -> None:
        self.wait_calls.append((claim, generation, reason_code, message))

    async def reactivate_waiting(self, archive_id: str, generation: int) -> None:
        return None

    async def decline_waiting(
        self,
        archive_id: str,
        reason_code: str,
        message: str,
    ) -> None:
        return None

    async def release(self, claim: TaskClaim) -> None:
        self.released.append(claim)

    async def admit_discovered(
        self,
        claim: TaskClaim,
        discovered_urls: tuple[str, ...],
        auth_generation: int = 0,
        final_url: str | None = None,
        redirect_chain: tuple[str, ...] = (),
    ) -> None:
        self.discovered.append((claim, discovered_urls))


class FakeAllocator(CaptureAllocator):
    def __init__(self, reservation: CaptureReservation) -> None:
        self.reservation = reservation
        self.released: list[CaptureReservation] = []

    async def reserve(self, attempt_id: str) -> CaptureReservation | None:
        return self.reservation

    async def renew(self, reservation: CaptureReservation) -> CaptureReservation:
        return reservation

    async def release(self, reservation: CaptureReservation) -> None:
        self.released.append(reservation)


class FakeAuthContexts(AuthContextStore):
    def __init__(self, generation: int) -> None:
        self.generation = generation

    async def load(self, archive_id: str) -> AuthContext:
        return AuthContext(generation=self.generation)


class FakeArtifacts(ArtifactStore):
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.discarded: list[tuple[TaskClaim, Path]] = []
        self.committed: list[tuple[TaskClaim, Path]] = []

    async def create_attempt_directory(self, claim: TaskClaim) -> Path:
        return self.directory

    async def persist_attempt(
        self,
        claim: TaskClaim,
        directory: Path,
        snapshot_id: str,
        warc_files: tuple[Path, ...],
    ) -> tuple[ArtifactReference, ...]:
        return ()

    async def discard_attempt(self, claim: TaskClaim, directory: Path) -> None:
        self.discarded.append((claim, directory))

    async def commit_attempt(self, claim: TaskClaim, directory: Path) -> None:
        self.committed.append((claim, directory))


class RejectingExecutor(CaptureExecutor):
    async def execute(
        self,
        url: str,
        output_dir: Path,
        auth_context: AuthContext,
    ) -> CaptureArtifact:
        raise AuthRejected(401)


async def test_auth_rejection_blocks_only_the_claim(tmp_path: Path) -> None:
    task = PageTask(
        archive_id="archive-1",
        url_key="url-key-1",
        url="https://example.org/private",
        depth=0,
    )
    claim = TaskClaim(
        task=task,
        attempt_id="attempt-1",
        fence=1,
        lease_until=time.time() + 3600,
    )
    reservation = CaptureReservation(
        attempt_id="attempt-1",
        reservation_id="reservation-1",
        slot_id="slot-1",
        fence=1,
        lease_until=time.time() + 3600,
    )

    tasks = FakeTaskRepository(claim)
    artifacts = FakeArtifacts(tmp_path)
    errors: list[Exception] = []

    async def on_error(error: Exception) -> None:
        errors.append(error)

    worker = ConcreteCaptureWorker(
        task_repository=tasks,
        capture_allocator=FakeAllocator(reservation),
        artifacts=artifacts,
        auth_contexts=FakeAuthContexts(generation=3),
        on_error=on_error,
    )
    worker.executor = RejectingExecutor()

    assert await worker(task.archive_id, task.url_key)
    assert tasks.wait_calls == [
        (
            claim,
            3,
            "auth_rejected",
            "authentication was rejected or expired (HTTP 401)",
        )
    ]
    assert tasks.completed == []
    assert tasks.failed == []
    assert tasks.released == []
    assert tasks.discovered == []
    assert artifacts.discarded == [(claim, tmp_path)]
    assert artifacts.committed == []
    assert len(errors) == 1
    assert isinstance(errors[0], AuthRejected)


async def test_auth_rejection_uses_the_loaded_generation(tmp_path: Path) -> None:
    task = PageTask(
        archive_id="archive-2",
        url_key="url-key-2",
        url="https://example.org/private",
        depth=0,
    )
    claim = TaskClaim(
        task=task,
        attempt_id="attempt-2",
        fence=1,
        lease_until=time.time() + 3600,
    )
    reservation = CaptureReservation(
        attempt_id="attempt-2",
        reservation_id="reservation-2",
        slot_id="slot-2",
        fence=1,
        lease_until=time.time() + 3600,
    )

    tasks = FakeTaskRepository(claim)

    async def on_error(error: Exception) -> None:
        return None

    worker = ConcreteCaptureWorker(
        task_repository=tasks,
        capture_allocator=FakeAllocator(reservation),
        artifacts=FakeArtifacts(tmp_path),
        auth_contexts=FakeAuthContexts(generation=7),
        on_error=on_error,
    )
    worker.executor = RejectingExecutor()

    await worker(task.archive_id, task.url_key)

    assert tasks.wait_calls[0][1] == 7
