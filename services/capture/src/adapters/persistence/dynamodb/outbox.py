from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from botocore.exceptions import ClientError

from application.capture.ports.clock import Clock
from domain.capture import (
    OutboxLeaseLostError,
    OutboxMessage,
)
from domain.capture.outbox import OutboxStore

from .error_handling import is_conditional_failure
from .mappers.outbox import message_from_record
from .queries.outbox import (
    claim_message,
    confirm_message,
    query_due_messages,
    reschedule_message,
)
from .records import OutboxRecord
from .utils import new_lease_token

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

OUTBOX_PENDING = "PENDING"
OUTBOX_CLAIMED = "CLAIMED"
OUTBOX_PUBLISHED = "PUBLISHED"


class DynamoDBOutbox(OutboxStore):
    """Claims due outbox records and records their publication outcome."""

    def __init__(
        self,
        client: DynamoDBClient,
        clock: Clock = time.time,
    ) -> None:
        self.client = client

        self.clock = clock

    async def claim(self, lease_duration: float) -> OutboxMessage | None:
        def try_claim(
            item: OutboxRecord,
            status: str,
            now: float,
        ) -> OutboxMessage | None:
            message_id = item.message_id
            due_at = item.next_attempt_at

            if not message_id:
                raise RuntimeError("DynamoDB returned an invalid outbox record")

            lease_token = new_lease_token()
            lease_until = now + lease_duration

            try:
                claimed = claim_message(
                    self.client,
                    message_id,
                    status,
                    OUTBOX_CLAIMED,
                    due_at,
                    lease_token,
                    lease_until,
                )
            except ClientError as error:
                if is_conditional_failure(error):
                    return None

                raise

            message = message_from_record(claimed)

            return OutboxMessage(
                message_id=message_id,
                message_type=message["type"],
                envelope=json.dumps(message, separators=(",", ":")).encode(),
                lease_token=lease_token,
            )

        def claim() -> OutboxMessage | None:
            now = self.clock()

            for status in (OUTBOX_PENDING, OUTBOX_CLAIMED):
                cursor: dict[str, Any] | None = None

                while True:
                    page = query_due_messages(
                        self.client,
                        status,
                        now,
                        cursor,
                    )

                    for item in page.items:
                        message = try_claim(item, status, now)

                        if message is not None:
                            return message

                    cursor = page.cursor

                    if not cursor:
                        break

            return None

        return await asyncio.to_thread(claim)

    async def confirm(self, message: OutboxMessage) -> None:
        def confirm() -> None:
            published_at = (
                datetime.fromtimestamp(self.clock(), UTC).isoformat().replace("+00:00", "Z")
            )

            try:
                confirm_message(
                    self.client,
                    message.message_id,
                    message.lease_token,
                    OUTBOX_CLAIMED,
                    OUTBOX_PUBLISHED,
                    published_at,
                    self.clock(),
                )
            except ClientError as error:
                if is_conditional_failure(error):
                    raise OutboxLeaseLostError("outbox message lease is no longer owned") from error

                raise

        await asyncio.to_thread(confirm)

    async def reschedule(self, message: OutboxMessage, delay: float) -> None:
        def reschedule() -> None:
            next_attempt_at = self.clock() + delay

            try:
                reschedule_message(
                    self.client,
                    message.message_id,
                    message.lease_token,
                    OUTBOX_CLAIMED,
                    OUTBOX_PENDING,
                    next_attempt_at,
                    self.clock(),
                )
            except ClientError as error:
                if is_conditional_failure(error):
                    raise OutboxLeaseLostError("outbox message lease is no longer owned") from error

                raise

        await asyncio.to_thread(reschedule)
