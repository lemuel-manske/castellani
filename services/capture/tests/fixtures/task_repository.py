import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.task import DynamoDBTaskRepository
from application.capture.ports.clock import Clock
from application.capture.ports.runtime import CrawlFinalizer
from domain.capture.discovery import DiscoveryPlanner
from domain.capture.task import TaskStore

LEASE_DURATION = 60.0


@pytest.fixture
def task_repository(
    dynamodb: DynamoDBClient,
    crawl_finalizer: CrawlFinalizer,
    discovery: DiscoveryPlanner,
    clock: Clock,
) -> TaskStore:
    return DynamoDBTaskRepository(
        dynamodb,
        lease_duration=LEASE_DURATION,
        finalize=crawl_finalizer,
        discovery=discovery,
        clock=clock,
    )
