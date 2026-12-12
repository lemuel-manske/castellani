import asyncio

from mypy_boto3_dynamodb.client import DynamoDBClient

from domain.capture import ArchiveID, PageID, Task, TaskCaptured, TaskStore
from topology.tables import TASK_TABLE
from utils.fn import complete_before_cancellation

from .items import task_captured_from_item, task_from_item


def find_task(client: DynamoDBClient, archive_id: ArchiveID, page_id: PageID) -> Task | None:
    response = client.get_item(
        TableName=TASK_TABLE,
        Key={"archive_id": {"S": archive_id}, "url_key": {"S": page_id.key}},
        ConsistentRead=True,
    )
    item = response.get("Item")

    if item is None:
        return None

    return task_from_item(item)


def find_capture(
    client: DynamoDBClient, archive_id: ArchiveID, page_id: PageID
) -> TaskCaptured | None:
    response = client.get_item(
        TableName=TASK_TABLE,
        Key={"archive_id": {"S": archive_id}, "url_key": {"S": page_id.key}},
        ConsistentRead=True,
    )
    item = response.get("Item")

    if item is None or "capture_event" not in item:
        return None

    return task_captured_from_item(item["capture_event"])


class DynamoTaskStore(TaskStore):
    def __init__(self, client: DynamoDBClient) -> None:
        self.client = client

    async def find(self, archive_id: ArchiveID, page_id: PageID) -> Task | None:
        def do_find() -> Task | None:
            return find_task(self.client, archive_id, page_id)

        return await complete_before_cancellation(asyncio.to_thread(do_find))

    async def find_capture(self, archive_id: ArchiveID, page_id: PageID) -> TaskCaptured | None:
        def do_find_capture() -> TaskCaptured | None:
            return find_capture(self.client, archive_id, page_id)

        return await complete_before_cancellation(asyncio.to_thread(do_find_capture))

    async def fail_pending(
        self, archive_id: ArchiveID, page_id: PageID, reason_code: str, message: str
    ) -> None:
        raise NotImplementedError
