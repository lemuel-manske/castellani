from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING
from uuid import uuid4

from botocore.exceptions import ClientError

from application.capture.ports.clock import Clock
from application.capture.ports.runtime import CrawlFinalizer
from domain.capture import (
    ADMISSION_CLOSED,
    ADMISSION_OPEN,
    TASK_CLAIMED,
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_PENDING,
    CaptureOutcome,
    CaptureRunMissing,
    ClaimedTask,
    InvalidTaskClaimRenewal,
    TaskClaimLostError,
    capture_page_message_id,
    is_supported_normalizer_version,
    new_attempt_id,
    page_captured_message_id,
    release_page_message_id,
)
from domain.capture.crawl import ClosedCrawl
from domain.capture.discovery import DiscoveryPlanner
from domain.capture.task import Task, TaskStore

from .error_handling import ConditionalWriteRejected, raise_unless_canceled_or_conditional
from .mappers.crawl import started_crawl_from_record
from .mappers.task import claim_from_record, unclaimed_task_from_record
from .queries.crawl import crawl_progress_update
from .queries.task import (
    admit_discoveries_transaction,
    claim_task_transaction,
    complete_task_transaction,
    finish_pending_task,
    finish_task,
    is_page_captured_message,
    is_release_message,
    read_depth,
    read_frontier,
    read_outbox,
    read_page_task,
    read_run,
    release_task_transaction,
    renew_task_transaction,
)
from .records import FrontierRecord
from .utils import (
    EXPONENTIAL_BACKOFF_ATTEMPTS,
    exponential_backoff,
    exponential_backoff_transact,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


def claim_is_owned(item: FrontierRecord | None, claim: ClaimedTask, now: float) -> bool:
    if (
        item is None
        or item.state != TASK_CLAIMED
        or item.attempt_id is None
        or item.fence is None
        or item.lease_until is None
    ):
        return False

    current = Task.of(claim_from_record(item))

    return current.same_owner_as(claim) and not current.is_expired(now)


class DynamoDBTaskRepository(TaskStore):
    """Acquires and renews fenced page-task claims against the Capture frontier."""

    def __init__(
        self,
        client: DynamoDBClient,
        lease_duration: float,
        discovery: DiscoveryPlanner,
        finalize: CrawlFinalizer,
        clock: Clock = time.time,
    ) -> None:
        self.client = client

        self.lease_duration = lease_duration
        self.discovery = discovery

        self.clock = clock
        self.finalize = finalize

    async def claim(self, archive_id: str, url_key: str) -> Task | None:
        def do_claim():
            now = self.clock()
            lease_until = now + self.lease_duration

            transaction = claim_task_transaction(
                archive_id,
                url_key,
                attempt_id,
                lease_until,
                now,
            )

            try:
                exponential_backoff_transact(self.client, transaction, str(uuid4()))
            except ConditionalWriteRejected:
                return None

            item = read_frontier(
                self.client,
                archive_id,
                url_key,
            )

            if item is None or item.attempt_id != attempt_id:
                return None

            return Task.of(claim_from_record(item))

        attempt_id = new_attempt_id()

        return await asyncio.to_thread(do_claim)

    async def renew(self, task: Task) -> Task:
        claim = task.ensure_claimed()

        def do_renew():
            now = self.clock()
            lease_until = now + self.lease_duration

            request_token = str(uuid4())

            transaction = renew_task_transaction(
                claim.task.archive_id,
                claim.task.url_key,
                claim.attempt_id,
                claim.fence,
                lease_until,
                now,
            )

            try:
                exponential_backoff_transact(self.client, transaction, request_token)
            except ConditionalWriteRejected as error:
                raise TaskClaimLostError("page-task claim is no longer owned") from error

            item = read_frontier(
                self.client,
                claim.task.archive_id,
                claim.task.url_key,
            )

            if item is None:
                raise TaskClaimLostError("page-task disappeared after lease renewal")

            renewed = claim_from_record(item)

            try:
                task.verify_renewal(renewed, now)
            except InvalidTaskClaimRenewal as error:
                raise TaskClaimLostError(
                    "page-task ownership changed after lease renewal"
                ) from error

            return Task.of(renewed)

        return await asyncio.to_thread(do_renew)

    async def complete(self, task: Task, outcome: CaptureOutcome) -> None:
        claim = task.ensure_claimed()
        if (
            claim.task.archive_id != outcome.archive_id
            or claim.task.url_key != outcome.url_key
            or claim.attempt_id != outcome.attempt_id
            or claim.fence != outcome.fence
        ):
            raise TaskClaimLostError("capture outcome does not belong to the claimed task")

        def do_complete() -> bool:
            message_id = page_captured_message_id(outcome.archive_id, outcome.snapshot_id)

            for _ in range(EXPONENTIAL_BACKOFF_ATTEMPTS):
                now = self.clock()

                depth = read_depth(self.client, outcome.archive_id, outcome.url_key)

                run = read_run(self.client, outcome.archive_id)

                if run is None:
                    raise CaptureRunMissing("Capture run disappeared during completion")

                if run.admission != ADMISSION_OPEN:
                    existing = read_frontier(self.client, outcome.archive_id, outcome.url_key)

                    if self._completion_is_replay(existing, outcome, message_id):
                        return run.admission == ADMISSION_CLOSED

                    raise TaskClaimLostError("page-task claim is no longer completable")

                started = started_crawl_from_record(run)
                updated = started.page_completed(now)

                transaction = complete_task_transaction(
                    outcome,
                    depth,
                    message_id,
                    now,
                    crawl_progress_update(started, updated),
                )

                try:
                    exponential_backoff_transact(self.client, transaction, None)

                    return isinstance(updated, ClosedCrawl)
                except ConditionalWriteRejected as error:
                    existing = read_frontier(
                        self.client,
                        outcome.archive_id,
                        outcome.url_key,
                    )

                    if self._completion_is_replay(existing, outcome, message_id):
                        current = read_run(self.client, outcome.archive_id)

                        return current is not None and current.admission == ADMISSION_CLOSED

                    current = read_run(self.client, outcome.archive_id)

                    if (
                        existing is not None
                        and existing.state == TASK_CLAIMED
                        and existing.attempt_id == outcome.attempt_id
                        and existing.fence == outcome.fence
                        and current is not None
                        and current.admission == ADMISSION_OPEN
                    ):
                        continue

                    raise TaskClaimLostError("page-task claim is no longer completable") from error

            raise TaskClaimLostError("page-task completion could not be committed")

        closed = await asyncio.to_thread(do_complete)

        if closed:
            await self.finalize(outcome.archive_id)

    async def fail(self, task: Task, reason_code: str, message: str) -> None:
        claim = task.ensure_claimed()

        def do_fail() -> bool:
            for attempt in range(EXPONENTIAL_BACKOFF_ATTEMPTS):
                now = self.clock()

                run = read_run(self.client, claim.task.archive_id)

                if run is None:
                    raise CaptureRunMissing("Capture run disappeared during failure")

                if run.admission != ADMISSION_OPEN:
                    raise TaskClaimLostError("page-task claim is no longer owned")

                started = started_crawl_from_record(run)
                updated = started.page_failed(now)

                try:
                    finish_task(
                        self.client,
                        claim.task.archive_id,
                        claim.task.url_key,
                        claim.attempt_id,
                        claim.fence,
                        TASK_FAILED,
                        reason_code,
                        message,
                        now,
                        crawl_progress_update(started, updated),
                    )

                    return isinstance(updated, ClosedCrawl)
                except ClientError as error:
                    raise_unless_canceled_or_conditional(error)

                    existing = read_frontier(
                        self.client,
                        claim.task.archive_id,
                        claim.task.url_key,
                    )
                    current = read_run(self.client, claim.task.archive_id)

                    if (
                        claim_is_owned(existing, claim, now)
                        and current is not None
                        and current.admission == ADMISSION_OPEN
                    ):
                        exponential_backoff(attempt)

                        continue

                    raise TaskClaimLostError("page-task claim is no longer owned") from error

            raise TaskClaimLostError("page-task failure could not be committed")

        closed = await asyncio.to_thread(do_fail)

        if closed:
            await self.finalize(claim.task.archive_id)

    async def fail_pending(
        self,
        archive_id: str,
        url_key: str,
        reason_code: str,
        message: str,
    ) -> None:
        def do_fail() -> bool:
            for attempt in range(EXPONENTIAL_BACKOFF_ATTEMPTS):
                now = self.clock()

                run = read_run(self.client, archive_id)

                if run is None:
                    raise CaptureRunMissing("Capture run disappeared during failure")

                existing = read_frontier(self.client, archive_id, url_key)

                if existing is not None and existing.state in (TASK_FAILED, TASK_COMPLETED):
                    return run.admission == ADMISSION_CLOSED

                if run.admission != ADMISSION_OPEN:
                    raise TaskClaimLostError("page-task failure could not be committed")

                if existing is None:
                    raise TaskClaimLostError("page-task failure could not be committed")

                try:
                    task = unclaimed_task_from_record(existing)
                    task.fail_unclaimed(now, reason_code, message)
                except ValueError as error:
                    raise TaskClaimLostError("page-task failure could not be committed") from error

                started = started_crawl_from_record(run)
                updated = started.page_failed(now)

                try:
                    finish_pending_task(
                        self.client,
                        task.page.archive_id,
                        task.page.url_key,
                        reason_code,
                        message,
                        now,
                        crawl_progress_update(started, updated),
                    )

                    return isinstance(updated, ClosedCrawl)
                except ClientError as error:
                    raise_unless_canceled_or_conditional(error)

                    existing = read_frontier(self.client, archive_id, url_key)
                    current = read_run(self.client, archive_id)

                    if existing is not None and existing.state in (
                        TASK_FAILED,
                        TASK_COMPLETED,
                    ):
                        return current is not None and current.admission == ADMISSION_CLOSED

                    if (
                        existing is not None
                        and existing.state in (TASK_PENDING, TASK_CLAIMED)
                        and current is not None
                        and current.admission == ADMISSION_OPEN
                    ):
                        exponential_backoff(attempt)

                        continue

                    raise TaskClaimLostError("page-task failure could not be committed") from error

            raise TaskClaimLostError("page-task failure could not be committed")

        closed = await asyncio.to_thread(do_fail)

        if closed:
            await self.finalize(archive_id)

    def _completion_is_replay(
        self,
        existing: FrontierRecord | None,
        outcome: CaptureOutcome,
        message_id: str,
    ) -> bool:
        if (
            existing is None
            or existing.state != TASK_COMPLETED
            or existing.snapshot_id != outcome.snapshot_id
        ):
            return False

        event = read_outbox(self.client, message_id)

        return event is not None and is_page_captured_message(
            event, outcome.archive_id, outcome.snapshot_id
        )

    async def admit_discovered(
        self,
        task: Task,
        discovered_urls: tuple[str, ...],
        final_url: str | None = None,
        redirect_chain: tuple[str, ...] = (),
    ) -> None:
        claim = task.ensure_claimed()

        def do_admit_discovered() -> None:
            archive_id = claim.task.archive_id
            retries = 0
            links_written = False

            while True:
                now = self.clock()

                run = read_run(self.client, archive_id)

                if run is None:
                    raise RuntimeError("Capture run does not exist")

                if not is_supported_normalizer_version(run.normalizer_version):
                    raise RuntimeError("unsupported URL normalizer version")

                if run.admission != ADMISSION_OPEN:
                    raise TaskClaimLostError("Capture run admission is closed")

                started = started_crawl_from_record(run)
                scope = started.scope

                scope.validate_navigation(final_url, redirect_chain)

                parent = read_page_task(self.client, archive_id, claim.task.url_key)

                if parent is None:
                    raise TaskClaimLostError("parent page-task disappeared")

                max_depth = started.max_depth
                maximum = started.max_pages
                admitted = started.admitted_pages
                discovered = parent.discover(discovered_urls, scope, max_depth)
                links = scope.filter_links(discovered_urls)

                plan = self.discovery.plan(
                    parent,
                    discovered,
                    scope,
                    max_depth,
                    admitted,
                    maximum,
                )
                message_ids = {
                    page.identity.cannon_url: capture_page_message_id(
                        archive_id, page.identity.cannon_url
                    )
                    for page in plan.new_pages
                }

                if not plan.new_pages and not plan.depth_updates:
                    if links_written or not links:
                        return

                updated = started.admit(plan.new_pages)

                transaction = admit_discoveries_transaction(
                    claim,
                    plan,
                    () if links_written else links,
                    message_ids,
                    crawl_progress_update(started, updated),
                    parent.depth,
                    now,
                )

                try:
                    exponential_backoff_transact(self.client, transaction, None)
                except ConditionalWriteRejected as error:
                    current_claim = read_frontier(self.client, archive_id, claim.task.url_key)

                    if not claim_is_owned(current_claim, claim, now):
                        raise TaskClaimLostError(
                            "parent page-task claim is no longer owned"
                        ) from error

                    current = read_run(self.client, archive_id)

                    if current is None or current.admission != ADMISSION_OPEN:
                        raise TaskClaimLostError("Capture run admission is closed") from error

                    if retries >= EXPONENTIAL_BACKOFF_ATTEMPTS - 1:
                        raise TaskClaimLostError(
                            "page-task discovery could not be committed"
                        ) from error

                    exponential_backoff(retries)
                    retries += 1

                    continue

                retries = 0
                links_written = True

        await asyncio.to_thread(do_admit_discovered)

    async def release(self, task: Task) -> None:
        claim = task.ensure_claimed()

        def do_release():
            now = self.clock()

            message_id = release_page_message_id(
                claim.task.archive_id,
                claim.task.url_key,
                claim.attempt_id,
                claim.fence,
            )

            transaction = release_task_transaction(
                claim,
                message_id,
                now,
            )

            try:
                exponential_backoff_transact(self.client, transaction, None)
            except ConditionalWriteRejected as error:
                existing = read_outbox(
                    self.client,
                    message_id,
                )

                if existing is None:
                    raise TaskClaimLostError("page-task claim is no longer releasable") from error

                if not is_release_message(existing, claim):
                    raise RuntimeError("CapturePage outbox message identity collision") from error

        await asyncio.to_thread(do_release)
