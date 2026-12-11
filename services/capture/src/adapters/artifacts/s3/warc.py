import asyncio
import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, cast

from mypy_boto3_s3.client import S3Client

from domain.capture import WARC, WARCArtifact, WARCArtifactID, WARCArtifactIntegrityError, WARCStore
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


def head(
    client: S3Client,
    artifact_id: WARCArtifactID,
) -> Head:
    raw = client.head_object(Bucket=WARC_BUCKET, Key=artifact_id)

    raw_meta = raw.get("Metadata", {})

    sha256 = raw_meta.get("sha256")
    content_length = raw_meta.get("ContentLength")
    version_id = raw_meta.get("VersionId")

    content_length = cast(int | None, content_length)

    assert sha256 is not None
    assert content_length is not None

    return Head(
        metadata=HeadMetadata(
            sha256=sha256,
            content_length=content_length,
            version_id=version_id,
        )
    )


def body(
    client: S3Client,
    artifact_id: WARCArtifactID,
    version_id: str | None = None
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

    while chunk := body.read(CHUNK_SIZE):
        yield chunk

    body.close()


class S3WARCStore(WARCStore):
    """Downloads WARC objects using their S3 keys as artifact IDs."""

    def __init__(self, client: S3Client) -> None:
        self.client = client

    async def download(self, artifact_id: WARCArtifactID, dest: Path) -> Path:
        def do_download() -> Path:
            dest.parent.mkdir(parents=True, exist_ok=True)

            head_ = head(self.client, artifact_id)

            artifact = WARCArtifact(
                artifact_id,
                WARC(
                    head_.metadata.sha256,
                    head_.metadata.content_length,
                )
            )

            version_id = head_.metadata.version_id

            temporary = None

            try:
                with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as file:
                    temporary = Path(file.name)

                    digest = hashlib.sha256()
                    size = 0

                    for chunk in body(
                        self.client,
                        artifact_id,
                        version_id
                    ):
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

        operation = asyncio.create_task(
            asyncio.to_thread(do_download)
        )

        try:
            return await asyncio.shield(operation)
        except asyncio.CancelledError:
            try:
                await operation
            except Exception:
                pass
            raise
