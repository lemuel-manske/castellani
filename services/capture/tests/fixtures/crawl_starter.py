import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.run import DynamoDBRunStarter
from ports.browser_auth import BrowserAuthStore
from ports.capture import CrawlStarter
from ports.clock import Clock


@pytest.fixture
def crawl_starter(
    dynamodb: DynamoDBClient,
    clock: Clock,
    browser_auth: BrowserAuthStore,
) -> CrawlStarter:
    return DynamoDBRunStarter(dynamodb, clock=clock, browser_auth=browser_auth)
