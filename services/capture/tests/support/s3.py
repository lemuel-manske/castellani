import os

from boto3.session import Session
from mypy_boto3_s3.client import S3Client
from mypy_boto3_s3.type_defs import DeleteTypeDef, ObjectIdentifierTypeDef

from config.environment import (
    CAPTURE_AWS_ACCESS_KEY_ID,
    CAPTURE_AWS_REGION,
    CAPTURE_AWS_SECRET_ACCESS_KEY,
    CAPTURE_S3_ENDPOINT_URL,
)
from topology.buckets import (
    ARCHIVE_ARTIFACTS_BUCKET,
    ARCHIVE_MANIFESTS_BUCKET,
)

BUCKETS: tuple[str, ...] = (
    ARCHIVE_ARTIFACTS_BUCKET,
    ARCHIVE_MANIFESTS_BUCKET,
)

DELETE_BATCH_SIZE = 1000


def new_s3_client() -> S3Client:
    return Session().client(
        "s3",
        endpoint_url=os.environ.get(CAPTURE_S3_ENDPOINT_URL),
        region_name=os.environ.get(CAPTURE_AWS_REGION),
        aws_access_key_id=os.environ.get(CAPTURE_AWS_ACCESS_KEY_ID),
        aws_secret_access_key=os.environ.get(CAPTURE_AWS_SECRET_ACCESS_KEY),
    )


def setup_s3(client: S3Client) -> None:
    for bucket in BUCKETS:
        try:
            client.create_bucket(Bucket=bucket)
        except client.exceptions.BucketAlreadyOwnedByYou:
            pass


def cleanup_s3(client: S3Client) -> None:
    for bucket in BUCKETS:
        objects: list[ObjectIdentifierTypeDef] = []

        pages = client.get_paginator("list_objects_v2").paginate(Bucket=bucket)

        for page in pages:
            for item in page.get("Contents", ()):
                key = item.get("Key")

                if key is not None:
                    objects.append({"Key": key})

        for offset in range(0, len(objects), DELETE_BATCH_SIZE):
            delete: DeleteTypeDef = {
                "Objects": objects[offset : offset + DELETE_BATCH_SIZE],
                "Quiet": True,
            }

            client.delete_objects(Bucket=bucket, Delete=delete)
