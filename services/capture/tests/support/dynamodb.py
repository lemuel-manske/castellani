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
from topology.tables import TASK_TABLE

TABLES: tuple[CreateTableInputTypeDef, ...] = (
    {
        "TableName": TASK_TABLE,
        "KeySchema": [
            {"AttributeName": "archive_id", "KeyType": "HASH"},
            {"AttributeName": "url_key", "KeyType": "RANGE"},
        ],
        "AttributeDefinitions": [
            {"AttributeName": "archive_id", "AttributeType": "S"},
            {"AttributeName": "url_key", "AttributeType": "S"},
        ],
        "BillingMode": "PAY_PER_REQUEST",
    },
)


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
        client.get_waiter("table_exists").wait(TableName=table["TableName"])


def cleanup_dynamodb(client: DynamoDBClient) -> None:
    for table in reversed(TABLES):
        client.delete_table(TableName=table["TableName"])
        client.get_waiter("table_not_exists").wait(TableName=table["TableName"])
