import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.browser_auth import DynamoDBBrowserAuthStore
from ports.browser_auth import BrowserAuthStore
from ports.clock import Clock

BROWSER_AUTH_KEY = b"0" * 32


@pytest.fixture
def browser_auth(dynamodb: DynamoDBClient, clock: Clock) -> BrowserAuthStore:
    return DynamoDBBrowserAuthStore(dynamodb, BROWSER_AUTH_KEY, clock=clock)
