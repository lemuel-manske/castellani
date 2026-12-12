import asyncio
import time

from botocore.exceptions import ClientError
from mypy_boto3_dynamodb.client import DynamoDBClient

from application.capture.ports.clock import Clock
from domain.capture import (
    URL,
    ArchiveID,
    CaptureClaim,
    CaptureTasks,
    Snapshot,
    Task,
    new_attempt_id,
)
from topology.tables import TASK_TABLE
from utils.fn import complete_before_cancellation

from .errors import is_conditional_failure
from .items import task_from_item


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
            "attribute_type(task_id, :string_type) AND "
            "(#status = :pending OR (#status = :running AND lease_until <= :now))"
        ),
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={
            ":running": {"S": "RUNNING"},
            ":pending": {"S": "PENDING"},
            ":attempt": {"S": attempt_id},
            ":lease": {"N": str(lease_until)},
            ":now": {"N": str(now)},
            ":one": {"N": "1"},
            ":string_type": {"S": "S"},
        },
        ReturnValues="ALL_NEW",
        ReturnValuesOnConditionCheckFailure="ALL_OLD",
    )

    item = response["Attributes"]

    task_id = item["task_id"].get("S")
    fence = item["fence"].get("N")

    assert task_id is not None
    assert fence is not None

    return CaptureClaim(
        archive_id=archive_id,
        task_id=task_id,
        attempt_id=attempt_id,
        fence=int(fence),
        lease_until=lease_until,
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

                if task is not None and task.status == "COMPLETED":
                    return None

                raise CaptureTaskUnavailable() from error

        return await complete_before_cancellation(asyncio.to_thread(do_claim))

    async def renew(self, claim: CaptureClaim) -> CaptureClaim:
        raise NotImplementedError

    async def get_task(self, claim: CaptureClaim) -> Task:
        raise NotImplementedError

    async def complete(
        self, claim: CaptureClaim, snapshot: Snapshot, outgoing_links: tuple[str, ...]
    ) -> None:
        raise NotImplementedError

    async def release(self, claim: CaptureClaim) -> None:
        raise NotImplementedError
