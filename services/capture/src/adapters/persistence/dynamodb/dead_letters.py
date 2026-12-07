from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from botocore.exceptions import ClientError

from application.capture.ports.clock import Clock
from domain.capture.dead_letter import DeadLetter, DeadLetterStore

from .error_handling import raise_unless_conditional_failure
from .queries.dead_letters import (
    find_dead_letter,
    record_dead_letter,
    resolve_dead_letter,
)

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


class DynamoDBDeadLetterLedger(DeadLetterStore):
    """Durable owner accounting for messages routed to a dead-letter queue."""

    def __init__(
        self,
        client: DynamoDBClient,
        clock: Clock = time.time,
    ) -> None:
        self.client = client
        self.clock = clock

    async def record(self, letter: DeadLetter) -> None:
        def do_record() -> None:
            try:
                record_dead_letter(self.client, letter, self.clock())
            except ClientError as error:
                raise_unless_conditional_failure(error)

        await asyncio.to_thread(do_record)

    async def find(self, message_id: str) -> DeadLetter | None:
        def do_find() -> DeadLetter | None:
            return find_dead_letter(self.client, message_id)

        return await asyncio.to_thread(do_find)

    async def resolve(self, message_id: str) -> None:
        def do_resolve() -> None:
            try:
                resolve_dead_letter(self.client, message_id, self.clock())
            except ClientError as error:
                raise_unless_conditional_failure(error)

        await asyncio.to_thread(do_resolve)
