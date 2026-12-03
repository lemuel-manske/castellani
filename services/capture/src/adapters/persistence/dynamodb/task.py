from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import replace
from typing import TYPE_CHECKING
from uuid import uuid4

from botocore.exceptions import ClientError

from domain.capture import (
    ADMISSION_CLOSED,
    ADMISSION_OPEN,
    DEFAULT_AUTH_GENERATION,
    TASK_CLAIMED,
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_PENDING,
    TASK_WAITING_FOR_AUTH,
    AuthGenerationChanged,
    CaptureOutcome,
    CaptureRunMissing,
    CrawlScope,
    DiscoveredPage,
    InvalidLeaseDuration,
    InvalidTaskClaimRenewal,
    OutOfScopeRedirect,
    PageTask,
    TaskClaim,
    TaskClaimLostError,
    capture_page_message_id,
    identify_discovered_pages,
    identify_url,
    is_supported_normalizer_version,
    new_attempt_id,
    page_captured_message_id,
    release_page_message_id,
)
from ports.capture import CrawlFinalizer, TaskRepository
from ports.clock import Clock

from .error_handling import ConditionalWriteRejected, raise_unless_canceled_or_conditional
from .queries.task import (
    DiscoveryPlan,
    admit_discoveries_transaction,
    auth_generation_changed,
    claim_from_item,
    claim_task_transaction,
    closes_run,
    complete_task_transaction,
    decline_waiting_transaction,
    finish_pending_task,
    finish_task,
    is_page_captured_message,
    is_release_message,
    query_waiting_tasks,
    reactivate_waiting_transaction,
    read_depth,
    read_frontier,
    read_outbox,
    read_page_task,
    read_run,
    release_task_transaction,
    renew_task_transaction,
    wait_for_auth_transaction,
)
from .utils import (
    EXPONENTIAL_BACKOFF_ATTEMPTS,
    exponential_backoff,
    exponential_backoff_transact,
)
from .values import (
    number_from_item,
    optional_number,
    optional_string,
    optional_string_set,
    string_from_item,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


MAX_NEW_PAGES_PER_BATCH = 30
MAX_DEPTH_UPDATES_PER_BATCH = 18


def scoped_links(discovered_urls: tuple[str, ...], scope: CrawlScope) -> tuple[str, ...]:
    links: list[str] = []

    for url in discovered_urls:
        if not scope.contains(url):
            continue

        try:
            identify_url(url)
        except ValueError:
            continue

        links.append(url)

    return tuple(dict.fromkeys(links))


class DynamoDBTaskRepository(TaskRepository):
    """Acquires and renews fenced page-task claims against the Capture frontier."""

    def __init__(
        self,
        client: DynamoDBClient,
        lease_duration: float,
        clock: Clock = time.time,
        finalize: CrawlFinalizer | None = None,
    ) -> None:
        if lease_duration <= 0:
            raise InvalidLeaseDuration("lease_duration must be positive")

        self.client = client

        self.lease_duration = lease_duration

        self.clock = clock
        self.finalize = finalize

    async def claim(self, archive_id: str, url_key: str) -> TaskClaim | None:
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

            if item is None or optional_string(item, "attemptId") != attempt_id:
                return None

            return claim_from_item(archive_id, url_key, item)

        attempt_id = new_attempt_id()

        return await asyncio.to_thread(do_claim)

    async def renew(self, claim: TaskClaim) -> TaskClaim:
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

            renewed = claim_from_item(
                claim.task.archive_id,
                claim.task.url_key,
                item,
            )

            try:
                claim.verify_renewal(renewed, now)
            except InvalidTaskClaimRenewal as error:
                raise TaskClaimLostError(
                    "page-task ownership changed after lease renewal"
                ) from error

            return renewed

        return await asyncio.to_thread(do_renew)

    async def complete(self, outcome: CaptureOutcome) -> None:
        def do_complete() -> bool:
            message_id = page_captured_message_id(outcome.archive_id, outcome.snapshot_id)

            for _ in range(EXPONENTIAL_BACKOFF_ATTEMPTS):
                now = self.clock()

                depth = read_depth(self.client, outcome.archive_id, outcome.url_key)

                run = read_run(self.client, outcome.archive_id)

                if run is None:
                    raise CaptureRunMissing("Capture run disappeared during completion")

                close = closes_run(run)

                transaction = complete_task_transaction(
                    outcome,
                    depth,
                    message_id,
                    now,
                    close,
                )

                try:
                    exponential_backoff_transact(self.client, transaction, None)

                    return close
                except ConditionalWriteRejected as error:
                    existing = read_frontier(
                        self.client,
                        outcome.archive_id,
                        outcome.url_key,
                    )

                    if (
                        existing is not None
                        and optional_string(existing, "state") == TASK_COMPLETED
                        and optional_string(existing, "snapshotId") == outcome.snapshot_id
                    ):
                        event = read_outbox(
                            self.client,
                            message_id,
                        )

                        if event is not None and is_page_captured_message(
                            event, outcome.archive_id, outcome.snapshot_id
                        ):
                            current = read_run(self.client, outcome.archive_id)

                            return (
                                current is not None
                                and optional_string(current, "admission") == ADMISSION_CLOSED
                            )

                    if auth_generation_changed(
                        self.client,
                        outcome.archive_id,
                        outcome.auth_generation,
                    ):
                        raise AuthGenerationChanged(
                            "authentication generation changed during capture completion"
                        ) from error

                    current = read_run(self.client, outcome.archive_id)

                    if (
                        existing is not None
                        and optional_string(existing, "state") == TASK_CLAIMED
                        and optional_string(existing, "attemptId") == outcome.attempt_id
                        and optional_number(existing, "fence") == outcome.fence
                        and current is not None
                        and optional_string(current, "admission") == ADMISSION_OPEN
                    ):
                        continue

                    raise TaskClaimLostError("page-task claim is no longer completable") from error

            raise TaskClaimLostError("page-task completion could not be committed")

        closed = await asyncio.to_thread(do_complete)

        if closed and self.finalize is not None:
            await self.finalize(outcome.archive_id)

    async def fail(self, claim: TaskClaim, reason_code: str, message: str) -> None:
        def do_fail() -> bool:
            for attempt in range(EXPONENTIAL_BACKOFF_ATTEMPTS):
                now = self.clock()

                run = read_run(self.client, claim.task.archive_id)

                if run is None:
                    raise CaptureRunMissing("Capture run disappeared during failure")

                close = closes_run(run)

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
                        close,
                    )

                    return close
                except ClientError as error:
                    raise_unless_canceled_or_conditional(error)

                    existing = read_frontier(
                        self.client,
                        claim.task.archive_id,
                        claim.task.url_key,
                    )
                    current = read_run(self.client, claim.task.archive_id)

                    if (
                        existing is not None
                        and optional_string(existing, "state") == TASK_CLAIMED
                        and optional_string(existing, "attemptId") == claim.attempt_id
                        and optional_number(existing, "fence") == claim.fence
                        and number_from_item(existing, "leaseUntil", default=0) > now
                        and current is not None
                        and optional_string(current, "admission") == ADMISSION_OPEN
                    ):
                        exponential_backoff(attempt)

                        continue

                    raise TaskClaimLostError("page-task claim is no longer owned") from error

            raise TaskClaimLostError("page-task failure could not be committed")

        closed = await asyncio.to_thread(do_fail)

        if closed and self.finalize is not None:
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

                close = closes_run(run)

                try:
                    finish_pending_task(
                        self.client,
                        archive_id,
                        url_key,
                        reason_code,
                        message,
                        now,
                        close,
                    )

                    return close
                except ClientError as error:
                    raise_unless_canceled_or_conditional(error)

                    existing = read_frontier(self.client, archive_id, url_key)
                    current = read_run(self.client, archive_id)

                    if existing is not None and optional_string(existing, "state") in (
                        TASK_FAILED,
                        TASK_COMPLETED,
                    ):
                        return (
                            current is not None
                            and optional_string(current, "admission") == ADMISSION_CLOSED
                        )

                    if (
                        existing is not None
                        and optional_string(existing, "state") in (TASK_PENDING, TASK_CLAIMED)
                        and current is not None
                        and optional_string(current, "admission") == ADMISSION_OPEN
                    ):
                        exponential_backoff(attempt)

                        continue

                    raise TaskClaimLostError("page-task failure could not be committed") from error

            raise TaskClaimLostError("page-task failure could not be committed")

        closed = await asyncio.to_thread(do_fail)

        if closed and self.finalize is not None:
            await self.finalize(archive_id)

    async def wait_for_auth(
        self,
        claim: TaskClaim,
        generation: int,
        reason_code: str,
        message: str,
    ) -> None:
        def do_wait() -> bool:
            now = self.clock()

            run = read_run(self.client, claim.task.archive_id)

            if run is None:
                raise CaptureRunMissing("Capture run disappeared while pausing for auth")

            transaction = wait_for_auth_transaction(
                claim,
                generation,
                reason_code,
                message,
                now,
                require_current_generation="cookieAuth" in run,
            )

            try:
                exponential_backoff_transact(self.client, transaction, None)
            except ConditionalWriteRejected as error:
                if "cookieAuth" in run and auth_generation_changed(
                    self.client, claim.task.archive_id, generation
                ):
                    return False

                existing = read_frontier(
                    self.client,
                    claim.task.archive_id,
                    claim.task.url_key,
                )

                if (
                    existing is not None
                    and optional_string(existing, "state") == TASK_WAITING_FOR_AUTH
                    and optional_number(existing, "authGeneration") == generation
                ):
                    return True

                raise TaskClaimLostError("page-task claim is no longer waitable") from error

            return True

        if not await asyncio.to_thread(do_wait):
            await self.release(claim)

    async def reactivate_waiting(self, archive_id: str, generation: int) -> None:
        def do_reactivate() -> None:
            waiting = query_waiting_tasks(self.client, archive_id)

            for url_key, attempt_id, fence, waiting_generation, _, _ in waiting:
                if waiting_generation > generation:
                    continue

                now = self.clock()

                message_id = release_page_message_id(
                    archive_id,
                    url_key,
                    attempt_id,
                    fence,
                )

                transaction = reactivate_waiting_transaction(
                    archive_id,
                    url_key,
                    attempt_id,
                    fence,
                    generation,
                    message_id,
                    now,
                )

                try:
                    exponential_backoff_transact(self.client, transaction, None)
                except ConditionalWriteRejected as error:
                    existing = read_frontier(self.client, archive_id, url_key)

                    if existing is not None and (
                        optional_string(existing, "state") != TASK_WAITING_FOR_AUTH
                        or (optional_number(existing, "authGeneration") or 0) > generation
                    ):
                        continue

                    raise TaskClaimLostError(
                        "waiting page-task could not be reactivated"
                    ) from error

        await asyncio.to_thread(do_reactivate)

    async def decline_waiting(
        self,
        archive_id: str,
        reason_code: str,
        message: str,
    ) -> None:
        def do_decline() -> bool:
            waiting = query_waiting_tasks(self.client, archive_id)
            closed = False

            for url_key, _, _, _, _, _ in waiting:
                now = self.clock()

                run = read_run(self.client, archive_id)

                if run is None:
                    raise CaptureRunMissing("Capture run disappeared during auth decline")

                close = closes_run(run)

                transaction = decline_waiting_transaction(
                    archive_id,
                    url_key,
                    reason_code,
                    message,
                    now,
                    close,
                )

                try:
                    exponential_backoff_transact(self.client, transaction, None)

                    closed = closed or close
                except ConditionalWriteRejected as error:
                    existing = read_frontier(self.client, archive_id, url_key)

                    if (
                        existing is not None
                        and optional_string(existing, "state") == TASK_FAILED
                        and optional_string(existing, "failureReason") == reason_code
                    ):
                        continue

                    raise TaskClaimLostError("waiting page-task could not be declined") from error

            return closed

        closed = await asyncio.to_thread(do_decline)

        if closed and self.finalize is not None:
            await self.finalize(archive_id)

    async def admit_discovered(
        self,
        claim: TaskClaim,
        discovered_urls: tuple[str, ...],
        auth_generation: int = DEFAULT_AUTH_GENERATION,
        final_url: str | None = None,
        redirect_chain: tuple[str, ...] = (),
    ) -> None:
        def do_admit_discovered() -> None:
            archive_id = claim.task.archive_id
            retries = 0
            links_written = False

            while True:
                now = self.clock()

                run = read_run(self.client, archive_id)

                if run is None:
                    raise RuntimeError("Capture run does not exist")

                if not is_supported_normalizer_version(optional_string(run, "normalizerVersion")):
                    raise RuntimeError("unsupported URL normalizer version")

                scope = CrawlScope.from_seed(
                    string_from_item(run, "seedUrl"),
                    optional_string_set(run, "allowedOrigins"),
                )

                visited_urls = (final_url, *redirect_chain)

                if not all(scope.contains(url) for url in visited_urls if url is not None):
                    raise OutOfScopeRedirect("capture reached a URL outside the run scope")

                parent = read_page_task(self.client, archive_id, claim.task.url_key)

                if parent is None:
                    raise TaskClaimLostError("parent page-task disappeared")

                max_depth = int(number_from_item(run, "maxDepth"))
                maximum = int(number_from_item(run, "maxPages"))
                admitted = int(number_from_item(run, "admittedPages", default=0))
                discovered = identify_discovered_pages(parent, discovered_urls, scope, max_depth)
                links = scoped_links(discovered_urls, scope)

                plan, message_ids = self._discovery_plan(
                    archive_id,
                    parent,
                    discovered,
                    scope,
                    max_depth,
                    admitted,
                    maximum,
                )

                if not plan.new_pages and not plan.depth_updates:
                    if links_written or not links:
                        return

                transaction = admit_discoveries_transaction(
                    claim,
                    plan,
                    () if links_written else links,
                    message_ids,
                    admitted,
                    auth_generation,
                    parent.depth,
                    now,
                )

                try:
                    exponential_backoff_transact(self.client, transaction, None)
                except ConditionalWriteRejected as error:
                    if auth_generation_changed(self.client, archive_id, auth_generation):
                        raise AuthGenerationChanged(
                            "authentication generation changed during discovery admission"
                        ) from error

                    if not self._parent_claim_is_owned(claim, now):
                        raise TaskClaimLostError(
                            "parent page-task claim is no longer owned"
                        ) from error

                    current = read_run(self.client, archive_id)

                    if current is None or optional_string(current, "admission") != ADMISSION_OPEN:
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

    def _discovery_plan(
        self,
        archive_id: str,
        parent: PageTask,
        discovered: tuple[DiscoveredPage, ...],
        scope: CrawlScope,
        max_depth: int,
        admitted: int,
        maximum: int,
    ) -> tuple[DiscoveryPlan, dict[str, str]]:
        queue = deque(discovered)
        new_pages: dict[str, DiscoveredPage] = {}
        depth_updates: dict[str, int] = {}
        seen: dict[str, int] = {}
        remaining = max(0, maximum - admitted)

        while queue:
            page = queue.popleft()
            url_key = page.identity.url_key

            if url_key == parent.url_key:
                continue

            previous_depth = seen.get(url_key)

            if previous_depth is not None and page.depth >= previous_depth:
                continue

            seen[url_key] = page.depth

            if url_key in new_pages:
                new_pages[url_key] = replace(new_pages[url_key], depth=page.depth)

                continue

            item = read_frontier(self.client, archive_id, url_key)

            if item is None:
                if len(new_pages) < remaining and len(new_pages) < MAX_NEW_PAGES_PER_BATCH:
                    new_pages[url_key] = page

                continue

            if optional_string(item, "navigationUrl") != page.identity.navigation_url:
                raise RuntimeError(
                    "URL identity hash collision: stored navigation identity differs"
                )

            current_depth = int(number_from_item(item, "depth", default=0))

            if current_depth <= page.depth:
                continue

            if len(depth_updates) >= MAX_DEPTH_UPDATES_PER_BATCH:
                continue

            depth_updates[url_key] = min(depth_updates.get(url_key, page.depth), page.depth)
            child_depth = page.depth + 1

            if child_depth > max_depth:
                continue

            for link in optional_string_set(item, "outgoingLinks"):
                if not scope.contains(link):
                    continue

                try:
                    identity = identify_url(link)
                except ValueError:
                    continue

                queue.append(DiscoveredPage(identity=identity, depth=child_depth))

        plan = DiscoveryPlan(
            new_pages=tuple(new_pages.values()),
            depth_updates=depth_updates,
        )
        message_ids = {
            url_key: capture_page_message_id(archive_id, url_key) for url_key in new_pages
        }

        return plan, message_ids

    def _parent_claim_is_owned(self, claim: TaskClaim, now: float) -> bool:
        item = read_frontier(self.client, claim.task.archive_id, claim.task.url_key)

        return (
            item is not None
            and optional_string(item, "state") == TASK_CLAIMED
            and optional_string(item, "attemptId") == claim.attempt_id
            and optional_number(item, "fence") == claim.fence
            and number_from_item(item, "leaseUntil", default=0) > now
        )

    async def release(self, claim: TaskClaim) -> None:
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
