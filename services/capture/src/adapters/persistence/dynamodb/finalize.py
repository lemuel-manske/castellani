from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from botocore.exceptions import ClientError

from adapters.serialization import artifact_document
from domain.capture import (
    ADMISSION_CLOSED,
    MANIFEST_PENDING,
    CaptureRunMissing,
    ManifestFinalization,
    ManifestSource,
    manifest_message_id,
)
from ports.capture import ArchiveFinalizationRepository
from ports.clock import Clock

from .error_handling import ConditionalWriteRejected, raise_unless_transaction_canceled
from .queries.common import transact_write_items
from .queries.finalize import (
    finalize_transaction,
    is_crawl_completed_message,
    is_published_manifest,
    manifest_source,
    pending_manifest_archives,
    plain_attributes,
    query_frontier,
    query_snapshots_for_frontier,
)
from .queries.task import read_outbox, read_run
from .values import optional_string

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


class DynamoDBArchiveFinalizationRepository(ArchiveFinalizationRepository):
    """Reads and commits the durable facts of a crawl manifest."""

    def __init__(
        self,
        client: DynamoDBClient,
        clock: Clock = time.time,
    ) -> None:
        self.client = client
        self.clock = clock

    async def read_manifest_source(self, archive_id: str) -> ManifestSource | None:
        def read() -> ManifestSource | None:
            run = read_run(self.client, archive_id)

            if run is None:
                raise CaptureRunMissing("Capture run disappeared during finalization")

            if (
                optional_string(run, "admission") != ADMISSION_CLOSED
                or optional_string(run, "manifestStatus") != MANIFEST_PENDING
            ):
                return None

            frontier = query_frontier(self.client, archive_id)

            return manifest_source(
                plain_attributes(run),
                query_snapshots_for_frontier(self.client, frontier),
                frontier,
            )

        return await asyncio.to_thread(read)

    async def commit_manifest(self, finalization: ManifestFinalization) -> None:
        def commit() -> None:
            transaction = finalize_transaction(
                archive_id=finalization.archive_id,
                artifact=artifact_document(finalization.artifact),
                digest=finalization.digest,
                occurred_at=finalization.occurred_at,
                message_id=manifest_message_id(finalization.archive_id),
                now=self.clock(),
                seed_ok=finalization.seed_succeeded,
                captured_count=finalization.captured_count,
                failed_count=finalization.failed_count,
            )

            try:
                transact_write_items(self.client, transaction)
            except ClientError as error:
                raise_unless_transaction_canceled(error)

                current = read_run(self.client, finalization.archive_id)

                if current is not None and is_published_manifest(current, finalization.digest):
                    existing = read_outbox(
                        self.client,
                        manifest_message_id(finalization.archive_id),
                    )

                    if existing is not None and is_crawl_completed_message(
                        existing,
                        finalization.archive_id,
                        finalization.digest,
                    ):
                        return

                raise ConditionalWriteRejected from error

        await asyncio.to_thread(commit)

    async def pending_manifest_archives(self) -> tuple[str, ...]:
        def list_pending() -> tuple[str, ...]:
            return pending_manifest_archives(self.client)

        return await asyncio.to_thread(list_pending)
