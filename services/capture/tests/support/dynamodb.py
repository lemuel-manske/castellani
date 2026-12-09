import os

from boto3.session import Session
from mypy_boto3_dynamodb.client import DynamoDBClient
from mypy_boto3_dynamodb.type_defs import CreateTableInputTypeDef

from config.environment import (
    CAPTURE_AWS_ACCESS_KEY_ID,
    CAPTURE_AWS_REGION,
    CAPTURE_AWS_SECRET_ACCESS_KEY,
    CAPTURE_DYNAMODB_ENDPOINT_URL,
)

TABLES: tuple[CreateTableInputTypeDef, ...] = ()


def new_dynamodb_client() -> DynamoDBClient:
    endpoint_url = os.environ.get(CAPTURE_DYNAMODB_ENDPOINT_URL)

    return Session().client(
        "dynamodb",
        endpoint_url=endpoint_url,
        region_name=os.environ.get(CAPTURE_AWS_REGION),
        aws_access_key_id=os.environ.get(CAPTURE_AWS_ACCESS_KEY_ID),
        aws_secret_access_key=os.environ.get(CAPTURE_AWS_SECRET_ACCESS_KEY),
    )


def setup_dynamodb(client: DynamoDBClient) -> None:
    for table in TABLES:
        client.create_table(**table)


def cleanup_dynamodb(client: DynamoDBClient) -> None:
    for table in reversed(TABLES):
        client.delete_table(TableName=table["TableName"])
