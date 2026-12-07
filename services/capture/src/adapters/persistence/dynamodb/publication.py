from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from botocore.exceptions import ClientError

from application.capture.ports.clock import Clock
from domain.capture import (
    ArtifactReference,
    CompensatingPackage,
    InvalidArchiveDecision,
    PackageCommitRejected,
    PendingPackage,
    PublishedPackage,
    archive_compensated_message_id,
    archive_prepared_message_id,
    archive_published_message_id,
)
from domain.capture.package import (
    DECISION_COMPENSATE,
    DECISION_PUBLISH,
    ArchivePublicationStore,
    Package,
)

from .error_handling import (
    ConditionalWriteRejected,
    raise_unless_conditional_failure,
    raise_unless_transaction_canceled,
)
from .mappers.package import (
    package_from_record,
    pending_package_from_record,
    prepared_package_from_record,
)
from .queries.publication import (
    begin_compensation as begin_compensation_query,
)
from .queries.publication import (
    claim_package as claim_package_query,
)
from .queries.publication import (
    complete_compensation as complete_compensation_query,
)
from .queries.publication import (
    is_compensated_message,
    is_prepared_message,
    is_published_message,
    scan_pending_packages,
)
from .queries.publication import (
    prepare_package as prepare_package_query,
)
from .queries.publication import (
    publish_package as publish_package_query,
)
from .queries.publication import (
    release_package as release_package_query,
)
from .queries.task import read_outbox, read_run
from .records import RunRecord

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


class DynamoDBArchivePublicationRepository(ArchivePublicationStore):
    """Durable run state for WACZ preparation and Coordinator decisions."""

    def __init__(
        self,
        client: DynamoDBClient,
        clock: Clock = time.time,
    ) -> None:
        self.client = client
        self.clock = clock

    async def claim_package(self, lease_duration: float) -> PendingPackage | None:
        def claim() -> PendingPackage | None:
            now = self.clock()
            lease_until = now + lease_duration
            owner = str(uuid4())
            cursor: dict[str, Any] | None = None

            while True:
                page = scan_pending_packages(self.client, now, cursor)

                for item in page.items:
                    pending = pending_package_from_record(item)

                    try:
                        claim_package_query(
                            self.client,
                            pending.archive_id,
                            now,
                            lease_until,
                            owner,
                        )
                    except ClientError as error:
                        raise_unless_conditional_failure(error)

                        continue

                    return replace(pending, lease_owner=owner)

                cursor = page.cursor

                if not cursor:
                    return None

        return await asyncio.to_thread(claim)

    async def release_package(self, pending: PendingPackage) -> None:
        def release() -> None:
            try:
                release_package_query(self.client, pending.archive_id, pending.lease_owner)
            except ClientError as error:
                raise_unless_conditional_failure(error)

        await asyncio.to_thread(release)

    async def prepare(
        self, pending: PendingPackage, artifact: ArtifactReference, occurred_at: str
    ) -> None:
        def commit() -> None:
            message_id = archive_prepared_message_id(
                pending.archive_id,
                pending.manifest_digest,
            )
            current = read_run(self.client, pending.archive_id)

            if self._preparation_is_replay(current, pending, artifact, message_id):
                return

            package = self._load_package(current, pending.archive_id)

            if package.state != pending:
                raise PackageCommitRejected("package preparation claim is no longer current")

            transition = package.prepare(artifact, occurred_at)

            try:
                prepare_package_query(
                    self.client,
                    transition,
                    message_id,
                    occurred_at,
                    self.clock(),
                )
            except ClientError as error:
                raise_unless_transaction_canceled(error)

                current = read_run(self.client, pending.archive_id)
                if self._preparation_is_replay(current, pending, artifact, message_id):
                    return

                raise PackageCommitRejected from error

        await asyncio.to_thread(commit)

    async def accept_publication(
        self,
        archive_id: str,
        package_digest: str,
        decision_version: int,
        correlation_id: str,
        occurred_at: str,
    ) -> None:
        def accept() -> None:
            message_id = archive_published_message_id(archive_id, decision_version)
            current = read_run(self.client, archive_id)
            package = self._load_package(current, archive_id)
            previous = package.state
            if isinstance(package.state, PublishedPackage):
                previous = package.state
                if (
                    package_digest != previous.package_digest
                    or decision_version < previous.decision_version
                ):
                    raise InvalidArchiveDecision("publication conflicts with the published package")
                if decision_version == previous.decision_version:
                    outbox = read_outbox(self.client, message_id)
                    if outbox is not None and is_published_message(outbox, previous):
                        return
                    raise InvalidArchiveDecision("published package has no matching outbox event")
                transition = replace(
                    previous,
                    correlation_id=correlation_id,
                    decision_version=decision_version,
                    occurred_at=occurred_at,
                )
            else:
                transition = package.publish(
                    package_digest=package_digest,
                    decision_version=decision_version,
                    correlation_id=correlation_id,
                    occurred_at=occurred_at,
                )

            try:
                publish_package_query(self.client, transition, message_id, self.clock())
            except ClientError as error:
                raise_unless_transaction_canceled(error)

                current = read_run(self.client, archive_id)
                outbox = read_outbox(self.client, message_id)

                package = self._load_package(current, archive_id)
                if (
                    isinstance(package.state, PublishedPackage)
                    and package.state.decision_version == decision_version
                    and package.state.package_digest == package_digest
                    and outbox is not None
                    and is_published_message(outbox, package.state)
                ):
                    return

                raise InvalidArchiveDecision(
                    "publication decision conflicts with local package facts"
                ) from error

        await asyncio.to_thread(accept)

    async def begin_compensation(
        self,
        archive_id: str,
        decision_version: int,
        reason_code: str,
        correlation_id: str,
        occurred_at: str,
    ) -> None:
        def begin() -> None:
            current = read_run(self.client, archive_id)
            package = self._load_package(current, archive_id)
            previous = package.state
            transition = package.compensate(
                decision_version=decision_version,
                reason_code=reason_code,
                correlation_id=correlation_id,
                occurred_at=occurred_at,
            )

            if transition is previous:
                return

            try:
                begin_compensation_query(self.client, transition)
            except ClientError as error:
                raise_unless_conditional_failure(error)

                current = read_run(self.client, archive_id)

                package = self._load_package(current, archive_id)
                previous = package.state
                package.compensate(
                    decision_version=decision_version,
                    reason_code=reason_code,
                    correlation_id=correlation_id,
                    occurred_at=occurred_at,
                )

                if package.state is previous:
                    return

                raise InvalidArchiveDecision(
                    "compensation decision conflicts with an existing decision"
                ) from error

        await asyncio.to_thread(begin)

    async def complete_compensation(self, archive_id: str, decision_version: int) -> None:
        def complete() -> None:
            message_id = archive_compensated_message_id(archive_id, decision_version)
            existing = read_outbox(self.client, message_id)
            current = read_run(self.client, archive_id)
            package = self._load_package(current, archive_id)
            if (
                not isinstance(package.state, CompensatingPackage)
                or package.state.decision_version != decision_version
            ):
                raise InvalidArchiveDecision("cleanup does not match the accepted compensation")
            transition = package.complete()
            if existing is not None and is_compensated_message(existing, transition):
                return

            try:
                complete_compensation_query(self.client, transition, message_id, self.clock())
            except ClientError as error:
                raise_unless_transaction_canceled(error)

                outbox = read_outbox(self.client, message_id)

                if outbox is not None and is_compensated_message(outbox, transition):
                    return

                raise ConditionalWriteRejected from error

        await asyncio.to_thread(complete)

    def _load_package(self, record: RunRecord | None, archive_id: str) -> Package:
        if record is None:
            raise InvalidArchiveDecision("archive does not exist")

        history = None

        if record.decision_version is not None and record.decision == DECISION_PUBLISH:
            history = read_outbox(
                self.client,
                archive_published_message_id(archive_id, record.decision_version),
            )
        elif record.decision_version is not None and record.decision == DECISION_COMPENSATE:
            history = read_outbox(
                self.client,
                archive_compensated_message_id(archive_id, record.decision_version),
            )
        elif record.package_manifest_digest is not None:
            history = read_outbox(
                self.client,
                archive_prepared_message_id(archive_id, record.package_manifest_digest),
            )

        return package_from_record(record, history)

    def _preparation_is_replay(
        self,
        record: RunRecord | None,
        pending: PendingPackage,
        artifact: ArtifactReference,
        message_id: str,
    ) -> bool:
        if record is None or record.package_digest is None:
            return False

        history = read_outbox(self.client, message_id)

        if history is None or not is_prepared_message(history, pending.archive_id, artifact.sha256):
            return False

        previous = prepared_package_from_record(record, history)

        return previous.matches_preparation(artifact.sha256, pending.manifest_digest)
