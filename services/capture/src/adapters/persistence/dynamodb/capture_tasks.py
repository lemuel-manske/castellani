import asyncio
import time

from botocore.exceptions import ClientError
from mypy_boto3_dynamodb.client import DynamoDBClient

from application.capture.ports.clock import Clock
from domain.capture import (
    TASK_COMPLETED,
    TASK_PENDING,
    TASK_RUNNING,
    URL,
    ArchiveID,
    CaptureClaim,
    CaptureTasks,
    Snapshot,
    Task,
    TaskCaptured,
    new_attempt_id,
)
from topology.tables import TASK_TABLE
from utils.fn import complete_before_cancellation

from .errors import is_conditional_failure
from .items import claim_from_item, task_captured_to_item, task_from_item

MAX_CLOCK_SKEW: float = 0.0001


class CaptureTaskUnavailable(RuntimeError):
    pass


def claim_task(
    client: DynamoDBClient,
    archive_id: ArchiveID,
    url: URL,
    attempt_id: str,
    now: float,
    lease_until: float,
) -> CaptureClaim:
    response = client.update_item(
        TableName=TASK_TABLE,
        Key={"archive_id": {"S": archive_id}, "url_key": {"S": url.key}},
        UpdateExpression=(
            "SET #status = :running, attempt_id = :attempt, lease_until = :lease ADD fence :one"
        ),
        ConditionExpression=(
            "(#status = :pending OR (#status = :running AND lease_until <= :now))"
        ),
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={
            ":running": {"S": TASK_RUNNING},
            ":pending": {"S": TASK_PENDING},
            ":attempt": {"S": attempt_id},
            ":lease": {"N": str(lease_until)},
            ":now": {"N": str(now)},
            ":one": {"N": "1"},
        },
        ReturnValues="ALL_NEW",
        ReturnValuesOnConditionCheckFailure="ALL_OLD",
    )

    return claim_from_item(response["Attributes"])


def renew_task(
    client: DynamoDBClient,
    claim: CaptureClaim,
    now: float,
    lease_until: float,
) -> CaptureClaim:
    response = client.update_item(
        TableName=TASK_TABLE,
        Key={"archive_id": {"S": claim.archive_id}, "url_key": {"S": claim.page_id.key}},
        UpdateExpression="SET lease_until = :lease",
        ConditionExpression=(
            "#status = :running AND attempt_id = :attempt AND fence = :fence "
            "AND lease_until = :previous AND lease_until > :now"
        ),
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={
            ":running": {"S": TASK_RUNNING},
            ":attempt": {"S": claim.attempt_id},
            ":fence": {"N": str(claim.fence)},
            ":previous": {"N": str(claim.lease_until)},
            ":now": {"N": str(now)},
            ":lease": {"N": str(lease_until)},
        },
        ReturnValues="ALL_NEW",
    )

    return claim_from_item(response["Attributes"])


def read_task(client: DynamoDBClient, claim: CaptureClaim) -> tuple[Task, CaptureClaim]:
    response = client.get_item(
        TableName=TASK_TABLE,
        Key={"archive_id": {"S": claim.archive_id}, "url_key": {"S": claim.page_id.key}},
        ConsistentRead=True,
    )
    item = response.get("Item")

    if item is None:
        raise CaptureTaskUnavailable()

    task = task_from_item(item)

    current = claim_from_item(item)

    return task, current


def release_task(client: DynamoDBClient, claim: CaptureClaim, now: float) -> None:
    client.update_item(
        TableName=TASK_TABLE,
        Key={"archive_id": {"S": claim.archive_id}, "url_key": {"S": claim.page_id.key}},
        UpdateExpression="SET #status = :pending REMOVE attempt_id, lease_until",
        ConditionExpression=(
            "#status = :running AND attempt_id = :attempt AND fence = :fence "
            "AND lease_until = :previous AND lease_until > :now"
        ),
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={
            ":pending": {"S": TASK_PENDING},
            ":running": {"S": TASK_RUNNING},
            ":attempt": {"S": claim.attempt_id},
            ":fence": {"N": str(claim.fence)},
            ":previous": {"N": str(claim.lease_until)},
            ":now": {"N": str(now)},
        },
    )


def complete_task(
    client: DynamoDBClient, claim: CaptureClaim, event: TaskCaptured, now: float
) -> None:
    client.update_item(
        TableName=TASK_TABLE,
        Key={"archive_id": {"S": claim.archive_id}, "url_key": {"S": claim.page_id.key}},
        UpdateExpression="SET #status = :completed, capture_event = :event",
        ConditionExpression=(
            "#status = :running AND attempt_id = :attempt AND fence = :fence "
            "AND lease_until = :previous AND lease_until > :now "
            "AND attribute_not_exists(capture_event)"
        ),
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={
            ":completed": {"S": TASK_COMPLETED},
            ":running": {"S": TASK_RUNNING},
            ":attempt": {"S": claim.attempt_id},
            ":fence": {"N": str(claim.fence)},
            ":previous": {"N": str(claim.lease_until)},
            ":now": {"N": str(now)},
            ":event": task_captured_to_item(event),
        },
    )


class DynamoCaptureTasks(CaptureTasks):
    def __init__(
        self,
        client: DynamoDBClient,
        lease_duration: float,
        clock: Clock = time.time,
    ) -> None:
        self.client = client
        self.lease_duration = lease_duration
        self.clock = clock

    async def claim(self, archive_id: ArchiveID, url: URL) -> CaptureClaim | None:
        def do_claim() -> CaptureClaim | None:
            now = self.clock()

            lease_until = now + self.lease_duration

            attempt_id = new_attempt_id()

            try:
                return claim_task(
                    self.client,
                    archive_id,
                    url,
                    attempt_id,
                    now,
                    lease_until,
                )
            except ClientError as error:
                if is_conditional_failure(error):
                    raise

                item = error.response.get("Item")

                task = task_from_item(item) if item else None

                if task is not None and task.status == TASK_COMPLETED:
                    return None

                raise CaptureTaskUnavailable() from error

        return await complete_before_cancellation(asyncio.to_thread(do_claim))

    async def renew(self, claim: CaptureClaim) -> CaptureClaim:
        def do_renew() -> CaptureClaim:
            now = self.clock()
            lease_until = max(now + self.lease_duration, claim.lease_until + MAX_CLOCK_SKEW)

            try:
                return renew_task(self.client, claim, now, lease_until)
            except ClientError as error:
                if is_conditional_failure(error):
                    raise

                raise CaptureTaskUnavailable() from error

        return await complete_before_cancellation(asyncio.to_thread(do_renew))

    async def get_task(self, claim: CaptureClaim) -> Task:
        def do_get_task() -> Task:
            task, current = read_task(self.client, claim)
            now = self.clock()

            if task.status != TASK_RUNNING:
                raise CaptureTaskUnavailable()

            if (
                current.archive_id != claim.archive_id
                or current.page_id != claim.page_id
                or current.attempt_id != claim.attempt_id
                or current.fence != claim.fence
                or current.lease_until <= now
                or claim.lease_until <= now
            ):
                raise CaptureTaskUnavailable()

            return task

        return await complete_before_cancellation(asyncio.to_thread(do_get_task))

    async def complete(
        self, claim: CaptureClaim, snapshot: Snapshot, outgoing_links: tuple[str, ...]
    ) -> None:
        task = await self.get_task(claim)

        if snapshot.capture_attempt_id != claim.attempt_id:
            raise ValueError("snapshot does not belong to capture attempt")

        completed = task.complete(snapshot, outgoing_links)
        event = completed.events[-1]

        def do_complete() -> None:
            try:
                complete_task(self.client, claim, event, self.clock())
            except ClientError as error:
                if is_conditional_failure(error):
                    raise

                raise CaptureTaskUnavailable() from error

        await complete_before_cancellation(asyncio.to_thread(do_complete))

    async def release(self, claim: CaptureClaim) -> None:
        def do_release() -> None:
            try:
                release_task(self.client, claim, self.clock())
            except ClientError as error:
                if is_conditional_failure(error):
                    raise

                raise CaptureTaskUnavailable() from error

        await complete_before_cancellation(asyncio.to_thread(do_release))
