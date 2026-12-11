import asyncio
import base64
import hashlib
import os
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.parse import quote

from botocore.exceptions import ClientError
from mypy_boto3_s3.client import S3Client

from domain.capture import (
    WARC,
    ArchiveID,
    WARCArtifact,
    WARCArtifactID,
    WARCArtifactIntegrityError,
    WARCStore,
)
from topology.buckets import WARC_BUCKET

CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class HeadMetadata:
    sha256: str
    content_length: int
    version_id: str | None


@dataclass(frozen=True)
class Head:
    metadata: HeadMetadata


def precondition_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in ("PreconditionFailed", "412")


def head(
    client: S3Client,
    artifact_id: WARCArtifactID,
) -> Head:
    raw = client.head_object(Bucket=WARC_BUCKET, Key=artifact_id)

    raw_meta = raw.get("Metadata", {})

    sha256 = raw_meta.get("sha256")
    content_length = raw.get("ContentLength")
    version_id = cast(str | None, raw.get("VersionId"))

    content_length = cast(int | None, content_length)

    if sha256 is None:
        raise WARCArtifactIntegrityError()
    assert content_length is not None

    return Head(
        metadata=HeadMetadata(
            sha256=sha256,
            content_length=content_length,
            version_id=version_id,
        )
    )


def body(
    client: S3Client, artifact_id: WARCArtifactID, version_id: str | None = None
) -> Iterator[bytes]:
    response = None

    if version_id is None:
        response = client.get_object(
            Bucket=WARC_BUCKET,
            Key=artifact_id,
        )
    else:
        response = client.get_object(
            Bucket=WARC_BUCKET,
            Key=artifact_id,
            VersionId=version_id,
        )

    body = response["Body"]

    try:
        while chunk := body.read(CHUNK_SIZE):
            yield chunk
    finally:
        body.close()


def put(client: S3Client, source: Path, archive_id: ArchiveID) -> WARCArtifact:
    digest = hashlib.sha256()
    size = 0

    with source.open("rb") as file:
        while chunk := file.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)

        sha256 = digest.hexdigest()
        key = f"archives/{quote(archive_id, safe='')}/{sha256}.warc.gz"
        file.seek(0)

        try:
            client.put_object(
                Bucket=WARC_BUCKET,
                Key=key,
                Body=file,
                ContentLength=size,
                Metadata={"sha256": sha256},
                ChecksumSHA256=base64.b64encode(digest.digest()).decode("ascii"),
                IfNoneMatch="*",
            )
        except ClientError as error:
            if not precondition_failed(error):
                raise

            existing = head(client, key)

            if existing.metadata.sha256 != sha256 or existing.metadata.content_length != size:
                raise WARCArtifactIntegrityError() from error

    return WARCArtifact(key, WARC(sha256, size))


class S3WARCStore(WARCStore):
    """Downloads WARC objects using their S3 keys as artifact IDs."""

    def __init__(self, client: S3Client) -> None:
        self.client = client

    async def save(self, source: Path, archive_id: ArchiveID) -> WARCArtifact:
        def do_save() -> WARCArtifact:
            return put(self.client, source, archive_id)

        operation = asyncio.create_task(asyncio.to_thread(do_save))

        try:
            return await asyncio.shield(operation)
        except asyncio.CancelledError:
            try:
                await operation
            except Exception:
                pass
            raise

    async def download(self, artifact_id: WARCArtifactID, dest: Path) -> Path:
        def do_download() -> Path:
            dest.parent.mkdir(parents=True, exist_ok=True)

            head_ = head(self.client, artifact_id)

            artifact = WARCArtifact(
                artifact_id,
                WARC(
                    head_.metadata.sha256,
                    head_.metadata.content_length,
                ),
            )

            version_id = head_.metadata.version_id

            temporary = None

            try:
                with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as file:
                    temporary = Path(file.name)

                    digest = hashlib.sha256()
                    size = 0

                    for chunk in body(self.client, artifact_id, version_id):
                        size += len(chunk)
                        digest.update(chunk)
                        file.write(chunk)

                if (
                    size != artifact.warc.content_length
                    or digest.hexdigest() != artifact.warc.digest
                ):
                    raise WARCArtifactIntegrityError()

                os.replace(temporary, dest)

                return dest
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)

        operation = asyncio.create_task(asyncio.to_thread(do_download))

        try:
            return await asyncio.shield(operation)
        except asyncio.CancelledError:
            try:
                await operation
            except Exception:
                pass
            raise
