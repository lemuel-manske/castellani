from __future__ import annotations

from typing import TYPE_CHECKING

from domain.capture.crawl import DiscoveredPage
from domain.capture.discovery import DiscoveryStore
from domain.capture.url import URL

from .queries.task import read_frontier

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient


class DynamoDBDiscoveryStore(DiscoveryStore):
    def __init__(self, client: DynamoDBClient) -> None:
        self.client = client

    def find(self, archive_id: str, url_key: str) -> DiscoveredPage | None:
        record = read_frontier(self.client, archive_id, url_key)

        if record is None:
            return None

        if record.navigation_url is None or record.fetch_url is None:
            raise RuntimeError("DynamoDB frontier record has incomplete URL identity")

        return DiscoveredPage(
            identity=URL(
                discovery_url=record.discovery_url or record.url,
                fetch_url=record.fetch_url,
                navigation_url=record.navigation_url,
                cannon_url=record.url_key,
            ),
            depth=record.depth,
            outgoing_links=record.outgoing_links,
        )
