import pytest
from mypy_boto3_dynamodb.client import DynamoDBClient

from adapters.persistence.dynamodb.alloc import DynamoDBCaptureAllocator
from application.capture.ports.clock import Clock
from domain.capture.allocation import CaptureReservationStore

LEASE_DURATION = 60.0
SLOT_COUNT = 2


@pytest.fixture
def capture_allocator(dynamodb: DynamoDBClient, clock: Clock) -> CaptureReservationStore:
    return DynamoDBCaptureAllocator(
        dynamodb,
        slot_count=SLOT_COUNT,
        lease_duration=LEASE_DURATION,
        clock=clock,
    )
