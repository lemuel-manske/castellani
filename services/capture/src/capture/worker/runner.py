import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from crawler import CaptureLimits, capture_page
from crawler.results import AuthRejected
from opentelemetry import trace

from capture.fault_injection import CaptureFaultInjection
from domain.capture import (
    DEFAULT_AUTH_GENERATION,
    AuthContext,
    AuthGenerationChanged,
    CaptureOutcome,
    CaptureReservation,
    PageCapture,
    TaskClaim,
    new_snapshot_id,
)
from ports.capture import (
    AuthContextStore,
    CaptureAllocator,
    HostRateLimiter,
    TaskRepository,
)
from ports.worker import ArtifactStore, CaptureArtifact, CaptureRunner, LeaseLostError
from utils.fn import awaitable, noop


class CaptureExecutor:
    """Executes a page capture and adapts its result to the worker artifact shape."""

    def __init__(self, limits: CaptureLimits | None = None) -> None:
        self.limits = limits or CaptureLimits()

    async def execute(
        self,
        url: str,
        output_dir: Path,
        auth_context: AuthContext,
    ) -> CaptureArtifact:
        with trace.get_tracer(__name__).start_as_current_span(
            "capture.page", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                result = await capture_page(
                    url,
                    output_dir,
                    limits=self.limits,
                    storage_state=auth_context.storage_state,
                )
            except Exception:
                span.set_status(trace.StatusCode.ERROR)
                raise

        return CaptureArtifact(
            capture=PageCapture(
                requested_url=result.requested_url,
                final_url=result.final_url,
                redirect_chain=result.redirect_chain,
                status_code=result.status_code,
                content_type=result.content_type,
                title=result.title,
                captured_at=result.captured_at,
                discovered_urls=result.discovered_urls,
            ),
            blocked_urls=result.blocked_urls,
            warc_files=result.warc_files,
        )


class ConcreteCaptureWorker(CaptureRunner):
    """Coordinates the lifecycle of a claimed page capture."""

    def __init__(
        self,
        task_repository: TaskRepository,
        capture_allocator: CaptureAllocator,
        host_rate_limiter: HostRateLimiter,
        artifacts: ArtifactStore,
        auth_contexts: AuthContextStore,
        limits: CaptureLimits | None = None,
        fault_injection: CaptureFaultInjection | None = None,
        on_error: Callable[[Exception], Awaitable[None]] | None = None,
    ) -> None:
        self.task_repository = task_repository
        self.capacity_allocator = capture_allocator
        self.host_rate_limiter = host_rate_limiter
        self.executor = CaptureExecutor(limits=limits)
        self.fault_injection = fault_injection or CaptureFaultInjection()
        self.artifacts = artifacts
        self.auth_contexts = auth_contexts

        self.on_error = on_error or awaitable(noop)

    async def __call__(self, archive_id: str, url_key: str) -> bool:
        claim = await self.task_repository.claim(archive_id, url_key)

        if claim is None:
            return False

        await self._execute_claim(claim)

        return True

    async def _execute_claim(self, claim: TaskClaim) -> None:
        claim_state = [claim]

        reservation_state: list[CaptureReservation | None] = [None]
        directory_state: list[Path | None] = [None]
        artifact_claim_state: list[TaskClaim | None] = [None]

        terminal_state = [False]

        auth_generation_state = [DEFAULT_AUTH_GENERATION]

        stop_heartbeat = asyncio.Event()
        lease_changed = asyncio.Event()

        heartbeat = asyncio.create_task(
            self._maintain_leases(
                claim_state,
                reservation_state,
                stop_heartbeat,
                lease_changed,
            )
        )

        operation = asyncio.create_task(
            self._run_claim(
                claim_state,
                reservation_state,
                directory_state,
                artifact_claim_state,
                terminal_state,
                auth_generation_state,
                lease_changed,
            )
        )

        try:
            done, _ = await asyncio.wait(
                (operation, heartbeat),
                return_when=asyncio.FIRST_COMPLETED,
            )

            if operation in done:
                stop_heartbeat.set()
                lease_changed.set()
                await heartbeat

                try:
                    await operation
                except AuthRejected as error:
                    await self.task_repository.wait_for_auth(
                        claim_state[0],
                        auth_generation_state[0],
                        str(error.reason_code.value),
                        str(error),
                    )

                    await self.on_error(error)

                    return
                except AuthGenerationChanged as error:
                    await self.task_repository.release(claim_state[0])

                    await self.on_error(error)

                    return
                except Exception as error:
                    if not terminal_state[0]:
                        await self.task_repository.fail(
                            claim_state[0],
                            str(getattr(error, "reason_code", "capture_failed")),
                            str(error),
                        )

                    await self.on_error(error)

                return

            heartbeat_error = heartbeat.exception()

            operation.cancel()

            await asyncio.gather(operation, return_exceptions=True)

            if heartbeat_error is not None:
                raise heartbeat_error

            raise LeaseLostError("lease heartbeat stopped unexpectedly")

        except asyncio.CancelledError:
            stop_heartbeat.set()
            lease_changed.set()

            operation.cancel()
            heartbeat.cancel()

            await asyncio.gather(operation, heartbeat, return_exceptions=True)

            raise

        finally:
            stop_heartbeat.set()
            lease_changed.set()

            if not heartbeat.done():
                heartbeat.cancel()

                await asyncio.gather(heartbeat, return_exceptions=True)

            directory = directory_state[0]

            artifact_claim = artifact_claim_state[0]

            if directory is not None and artifact_claim is not None and not terminal_state[0]:
                try:
                    await self.artifacts.discard_attempt(claim, directory)
                except Exception as error:
                    await self.on_error(error)

            reservation = reservation_state[0]

            if reservation is not None:
                try:
                    await self.capacity_allocator.release(reservation)
                except Exception as error:
                    await self.on_error(error)

    async def _run_claim(
        self,
        claim_state: list[TaskClaim],
        reservation_state: list[CaptureReservation | None],
        directory_state: list[Path | None],
        artifact_claim_state: list[TaskClaim | None],
        terminal_state: list[bool],
        auth_generation_state: list[int],
        lease_changed: asyncio.Event,
    ) -> None:
        await self.host_rate_limiter.wait(
            claim_state[0].task.url,
            claim_state[0].attempt_id,
        )

        reservation = await self.capacity_allocator.reserve(claim_state[0].attempt_id)

        if reservation is None:
            await self.task_repository.release(claim_state[0])

            terminal_state[0] = True

            return

        reservation_state[0] = reservation

        lease_changed.set()

        artifact_claim = claim_state[0]

        directory = await self.artifacts.create_attempt_directory(artifact_claim)

        artifact_claim_state[0] = artifact_claim
        directory_state[0] = directory

        auth_context = await self.auth_contexts.load(claim_state[0].task.archive_id)

        auth_generation_state[0] = auth_context.generation

        await self.fault_injection.before_capture(
            claim_state[0].task.archive_id,
            claim_state[0].task.url_key,
        )

        artifact: CaptureArtifact = await self.executor.execute(
            claim_state[0].task.url,
            directory,
            auth_context,
        )

        await self.task_repository.admit_discovered(
            claim_state[0],
            artifact.capture.discovered_urls,
            auth_context.generation,
            artifact.capture.final_url,
            artifact.capture.redirect_chain,
        )

        claim = claim_state[0]

        snapshot_id = new_snapshot_id()

        warc_artifacts = await self.artifacts.persist_attempt(
            claim,
            directory,
            snapshot_id,
            artifact.warc_files,
        )

        await self.fault_injection.after_artifact_persisted(
            claim.task.archive_id,
            claim.task.url_key,
        )

        outcome = CaptureOutcome(
            archive_id=claim.task.archive_id,
            url_key=claim.task.url_key,
            attempt_id=claim.attempt_id,
            fence=claim.fence,
            snapshot_id=snapshot_id,
            capture=artifact.capture,
            warc_artifacts=warc_artifacts,
            auth_generation=auth_context.generation,
            missing_resources=artifact.blocked_urls,
        )

        await self.task_repository.complete(outcome)

        terminal_state[0] = True

        await self.artifacts.commit_attempt(claim, directory)

    async def _maintain_leases(
        self,
        claim_state: list[TaskClaim],
        reservation_state: list[CaptureReservation | None],
        stop: asyncio.Event,
        lease_changed: asyncio.Event,
    ) -> None:
        while not stop.is_set():
            claim = claim_state[0]
            reservation = reservation_state[0]

            expiries = [claim.lease_until]

            if reservation is not None:
                expiries.append(reservation.lease_until)

            remaining = min(expiries) - time.time()

            if remaining <= 0:
                raise LeaseLostError("an execution lease expired before it could be renewed")

            lease_changed.clear()

            try:
                await asyncio.wait_for(lease_changed.wait(), timeout=remaining / 3)

                if stop.is_set():
                    return

                continue
            except TimeoutError:
                if stop.is_set():
                    return

            claim = claim_state[0]
            reservation = reservation_state[0]

            remaining = (
                min(
                    [claim.lease_until]
                    + ([reservation.lease_until] if reservation is not None else [])
                )
                - time.time()
            )

            if remaining <= 0:
                raise LeaseLostError("an execution lease expired before renewal began")

            try:
                if reservation is None:
                    renewed_claim = await asyncio.wait_for(
                        self.task_repository.renew(claim),
                        timeout=remaining * 0.8,
                    )

                    claim.verify_renewal(renewed_claim, time.time())

                    claim_state[0] = renewed_claim

                    continue

                renewals = await asyncio.wait_for(
                    asyncio.gather(
                        self.task_repository.renew(claim),
                        self.capacity_allocator.renew(reservation),
                        return_exceptions=True,
                    ),
                    timeout=remaining * 0.8,
                )

                renewed_claim, renewed_reservation = renewals

                if not isinstance(renewed_claim, BaseException):
                    claim.verify_renewal(renewed_claim, time.time())

                    claim_state[0] = renewed_claim

                if not isinstance(renewed_reservation, BaseException):
                    reservation.verify_renewal(renewed_reservation, time.time())

                    reservation_state[0] = renewed_reservation

                if isinstance(renewed_claim, BaseException):
                    raise renewed_claim

                if isinstance(renewed_reservation, BaseException):
                    raise renewed_reservation

            except Exception as error:
                raise LeaseLostError("failed to renew execution ownership") from error
