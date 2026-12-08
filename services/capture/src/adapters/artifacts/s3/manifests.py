from __future__ import annotations

import asyncio
import hashlib
from typing import TYPE_CHECKING

from domain.capture import ArtifactReference, manifest_key, artifacts
from domain.capture.manifest import ManifestArtifactsStore
from topology.buckets import ARCHIVE_MANIFESTS_BUCKET

from .common import read_object

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client


class S3ManifestArtifacts(ManifestArtifactsStore):
    def __init__(self, client: S3Client) -> None:
        self.client = client

    async def persist_manifest(self, archive_id: str, body: bytes) -> artifacts.ArtifactReference:
        def persist() -> artifacts.ArtifactReference:
            digest = hashlib.sha256(body).hexdigest()
            key = manifest_key(archive_id, digest)

            self.client.put_object(
                Bucket=ARCHIVE_MANIFESTS_BUCKET,
                Key=key,
                Body=body,
                ContentType="application/json",
            )

            return artifacts.ArtifactReference(
                bucket=ARCHIVE_MANIFESTS_BUCKET,
                key=key,
                sha256=digest,
                size_bytes=len(body),
            )

        return await asyncio.to_thread(persist)

    async def read_manifest(self, key: str) -> tuple[bytes, artifacts.ArtifactReference]:
        def read() -> tuple[bytes, artifacts.ArtifactReference]:
            body = read_object(self.client, ARCHIVE_MANIFESTS_BUCKET, key)

            return body, artifacts.ArtifactReference(
                bucket=ARCHIVE_MANIFESTS_BUCKET,
                key=key,
                sha256=hashlib.sha256(body).hexdigest(),
                size_bytes=len(body),
            )

        return await asyncio.to_thread(read)
