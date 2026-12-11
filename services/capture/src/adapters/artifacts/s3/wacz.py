import asyncio
import base64
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.parse import quote

from botocore.exceptions import ClientError
from mypy_boto3_s3.client import S3Client

from domain.capture import (
    WACZ,
    ArchiveID,
    CrawlManifestID,
    WACZAlreadyExists,
    WACZArtifact,
    WACZStore,
)
from topology.buckets import WACZ_BUCKET

CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class HeadMetadata:
    manifest_id: str
    sha256: str
    content_length: int


@dataclass(frozen=True)
class Head:
    metadata: HeadMetadata


def precondition_failed(
    error: ClientError,
) -> bool:
    return error.response.get("Error", {}).get("Code") in ("PreconditionFailed", "412")


def artifact_key(archive_id: ArchiveID) -> str:
    return f"archives/{quote(archive_id, safe='')}/archive.wacz"


def head(
    client: S3Client,
    key: str,
) -> Head:
    raw = client.head_object(Bucket=WACZ_BUCKET, Key=key)

    raw_meta = raw.get("Metadata", {})

    content_length = raw.get("ContentLength")

    sha256 = raw_meta.get("sha256")
    manifest_id = raw_meta.get("manifestid")

    content_length = cast(int | None, content_length)

    assert sha256 is not None
    assert manifest_id is not None
    assert content_length is not None

    return Head(
        metadata=HeadMetadata(
            manifest_id=manifest_id,
            sha256=sha256,
            content_length=content_length,
        )
    )


def put(
    client: S3Client,
    source: Path,
    archive_id: ArchiveID,
    manifest_id: CrawlManifestID,
) -> tuple[str, int, str]:
    key = artifact_key(archive_id)

    size = 0
    digest = hashlib.sha256()

    with source.open("rb") as file:
        while chunk := file.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)

        sha256 = digest.hexdigest()
        file.seek(0)

        try:
            client.put_object(
                Bucket=WACZ_BUCKET,
                Key=key,
                Body=file,
                ContentLength=size,
                ContentType="application/wacz",
                Metadata={"sha256": sha256, "manifestId": manifest_id},
                ChecksumSHA256=base64.b64encode(digest.digest()).decode("ascii"),
                IfNoneMatch="*",
            )
        except ClientError as error:
            if not precondition_failed(error):
                raise

            existing = head(client, key)

            if (
                existing.metadata.sha256 != sha256
                or existing.metadata.manifest_id != manifest_id
                or existing.metadata.content_length != size
            ):
                raise WACZAlreadyExists() from error

    return key, size, sha256


class S3WACZStore(WACZStore):
    def __init__(self, client: S3Client) -> None:
        self.client = client

    async def save(
        self,
        source: Path,
        archive_id: ArchiveID,
        manifest_id: CrawlManifestID,
    ) -> WACZArtifact:
        def do_save() -> WACZArtifact:
            key, size, sha256 = put(
                self.client,
                source,
                archive_id,
                manifest_id,
            )

            return WACZArtifact(
                id_=key,
                archive_id=archive_id,
                manifest_id=manifest_id,
                wacz=WACZ(digest=sha256, content_length=size),
            )

        operation = asyncio.create_task(asyncio.to_thread(do_save))

        try:
            return await asyncio.shield(operation)
        except asyncio.CancelledError:
            try:
                await operation
            except Exception:
                pass
            raise

    async def delete(self, archive_id: ArchiveID) -> None:
        def do_delete() -> None:
            self.client.delete_object(Bucket=WACZ_BUCKET, Key=artifact_key(archive_id))

        operation = asyncio.create_task(asyncio.to_thread(do_delete))

        try:
            await asyncio.shield(operation)
        except asyncio.CancelledError:
            try:
                await operation
            except Exception:
                pass
            raise
