import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.run import DynamoDBCrawlStarter
from ports.capture import CrawlStarter
from ports.clock import Clock


@pytest.fixture
def crawl_starter(dynamodb: DynamoDBClient, clock: Clock) -> CrawlStarter:
    return DynamoDBCrawlStarter(dynamodb, clock=clock)
