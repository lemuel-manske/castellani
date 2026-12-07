import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.run import DynamoDBCrawlStarter
from application.capture.ports.clock import Clock
from domain.capture.crawl import CrawlStarterStore


@pytest.fixture
def crawl_starter(dynamodb: DynamoDBClient, clock: Clock) -> CrawlStarterStore:
    return DynamoDBCrawlStarter(dynamodb, clock=clock)
