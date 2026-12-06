from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

from mypy_boto3_s3.type_defs import ObjectIdentifierTypeDef

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

DELETE_BATCH_SIZE = 1000


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def read_object(client: S3Client, bucket: str, key: str) -> bytes:
    body = client.get_object(Bucket=bucket, Key=key)["Body"]

    try:
        return body.read()
    finally:
        body.close()


def delete_objects_by_prefix(client: S3Client, bucket: str, prefixes: tuple[str, ...]) -> int:
    deleted = 0

    paginator = client.get_paginator("list_objects_v2")

    for prefix in prefixes:
        objects: list[ObjectIdentifierTypeDef] = []

        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            for item in page.get("Contents", ()):
                key = item.get("Key")

                if key is not None:
                    objects.append({"Key": key})

        for offset in range(0, len(objects), DELETE_BATCH_SIZE):
            batch = objects[offset : offset + DELETE_BATCH_SIZE]

            client.delete_objects(
                Bucket=bucket,
                Delete={"Objects": batch, "Quiet": True},
            )

            deleted += len(batch)

    return deleted
