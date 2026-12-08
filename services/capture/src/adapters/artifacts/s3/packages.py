from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

from domain.capture import ArtifactReference, artifacts
from domain.capture.package import PackageArtifactsStore
from topology.buckets import ARCHIVE_ARTIFACTS_BUCKET

from .common import file_digest, read_object
from .keys import package_key

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client


class S3PackageArtifacts(PackageArtifactsStore):
    def __init__(self, client: S3Client) -> None:
        self.client = client

    async def download_artifact(self, reference: artifacts.ArtifactReference, destination: Path) -> Path:
        def download() -> Path:
            body = read_object(
                self.client,
                reference.bucket,
                reference.key,
            )

            sha256 = hashlib.sha256(body).hexdigest()

            if sha256 != reference.sha256:
                raise RuntimeError(f"artifact checksum mismatch for {reference.key}")

            if len(body) != reference.size_bytes:
                raise RuntimeError(f"artifact size mismatch for {reference.key}")

            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(body)

            return destination

        return await asyncio.to_thread(download)

    async def persist_package(
        self,
        path: Path,
        archive_id: str,
        manifest_digest: str,
    ) -> artifacts.ArtifactReference:
        def upload() -> artifacts.ArtifactReference:
            digest = file_digest(path)

            key = package_key(archive_id, manifest_digest, digest)

            self.client.upload_file(
                str(path),
                ARCHIVE_ARTIFACTS_BUCKET,
                key,
                ExtraArgs={
                    "Metadata": {
                        "sha256": digest,
                        "manifestDigest": manifest_digest,
                    }
                },
            )

            metadata = self.client.head_object(Bucket=ARCHIVE_ARTIFACTS_BUCKET, Key=key)

            if metadata.get("Metadata", {}).get("sha256") != digest:
                raise RuntimeError(f"S3 package checksum metadata mismatch for {key}")

            size_bytes = path.stat().st_size

            if metadata.get("ContentLength") != size_bytes:
                raise RuntimeError(f"S3 package size mismatch for {key}")

            return artifacts.ArtifactReference(
                bucket=ARCHIVE_ARTIFACTS_BUCKET,
                key=key,
                sha256=digest,
                size_bytes=size_bytes,
            )

        return await asyncio.to_thread(upload)
