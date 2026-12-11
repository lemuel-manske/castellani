import os
from collections.abc import AsyncIterator, Iterator

import aio_pika
import pytest
from aio_pika.abc import AbstractRobustConnection
from mypy_boto3_dynamodb.client import DynamoDBClient
from mypy_boto3_s3.client import S3Client
from support.clock import SimpleClock, SimpleSleeper
from support.dynamodb import cleanup_dynamodb, new_dynamodb_client, setup_dynamodb
from support.s3 import cleanup_s3, new_s3_client, setup_s3

from adapters.artifacts.s3.wacz import S3WACZStore
from adapters.artifacts.s3.warc import S3WARCStore
from config.environment import CAPTURE_RABBITMQ_URL


@pytest.fixture
def sleeper(
    clock: SimpleClock,
) -> Iterator[SimpleSleeper]:
    sleeper = SimpleSleeper(clock)

    yield sleeper


@pytest.fixture
def clock() -> Iterator[SimpleClock]:
    clock = SimpleClock()

    try:
        yield clock
    finally:
        clock.restart()


@pytest.fixture
def dynamodb() -> Iterator[DynamoDBClient]:
    client = new_dynamodb_client()

    setup_dynamodb(client)

    try:
        yield client
    finally:
        cleanup_dynamodb(client)


@pytest.fixture
async def rabbitmq() -> AsyncIterator[AbstractRobustConnection]:
    connection = await aio_pika.connect_robust(os.getenv(CAPTURE_RABBITMQ_URL))

    try:
        yield connection
    finally:
        await connection.close()


@pytest.fixture
def s3() -> Iterator[S3Client]:
    client = new_s3_client()

    setup_s3(client)

    try:
        yield client
    finally:
        cleanup_s3(client)


@pytest.fixture
def warc_store(s3: S3Client) -> S3WARCStore:
    return S3WARCStore(s3)


@pytest.fixture
def wacz_store(s3: S3Client) -> S3WACZStore:
    return S3WACZStore(s3)
