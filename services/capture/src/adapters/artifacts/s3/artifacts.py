from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from domain.capture import ArtifactReference, Task, artifacts
from domain.capture.capture import CaptureAttemptStore
from topology.buckets import ARCHIVE_ARTIFACTS_BUCKET

from .common import file_digest
from .keys import staging_artifact_key

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

DEFAULT_STAGING_ROOT = Path("/tmp/castellani/capture")


class S3AttemptStore(CaptureAttemptStore):
    """Uploads attempt-scoped WARC artifacts to private, immutable S3 keys."""

    def __init__(
        self,
        client: S3Client,
        staging_root: Path = DEFAULT_STAGING_ROOT,
    ) -> None:
        self.client = client

        self.staging_root = staging_root

    async def new_attempt(self, task: Task) -> Path:
        directory = self.staging_root / quote(task.ensure_claimed().attempt_id, safe="")

        await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)

        return directory

    async def persist_attempt(
        self,
        task: Task,
        directory: Path,
        snapshot_id: str,
        warc_files: tuple[Path, ...],
    ) -> tuple[artifacts.ArtifactReference, ...]:
        claim = task.ensure_claimed()

        def upload_artifacts() -> tuple[artifacts.ArtifactReference, ...]:
            if not warc_files:
                raise ValueError("a capture must produce at least one WARC file")

            root = directory.resolve(strict=True)

            references: list[artifacts.ArtifactReference] = []
            seen_keys: set[str] = set()

            for path in warc_files:
                resolved = path.resolve(strict=True)

                if not resolved.is_file():
                    raise ValueError(f"capture artifact is not a regular file: {path}")

                relative = resolved.relative_to(root)

                if relative in (Path("."), Path("")):
                    raise ValueError("capture artifact must have a relative file name")

                key = staging_artifact_key(claim, snapshot_id, relative)

                if key in seen_keys:
                    raise ValueError(f"duplicate artifact key: {key}")

                seen_keys.add(key)

                sha256 = file_digest(resolved)

                size_bytes = resolved.stat().st_size

                self.client.upload_file(
                    str(resolved),
                    ARCHIVE_ARTIFACTS_BUCKET,
                    key,
                    ExtraArgs={"Metadata": {"sha256": sha256}},
                )

                metadata = self.client.head_object(Bucket=ARCHIVE_ARTIFACTS_BUCKET, Key=key)

                if metadata.get("Metadata", {}).get("sha256") != sha256:
                    raise RuntimeError(f"S3 artifact checksum metadata mismatch for {key}")

                if metadata.get("ContentLength") != size_bytes:
                    raise RuntimeError(f"S3 artifact size mismatch for {key}")

                references.append(
                    artifacts.ArtifactReference(
                        bucket=ARCHIVE_ARTIFACTS_BUCKET,
                        key=key,
                        sha256=sha256,
                        size_bytes=size_bytes,
                    )
                )

            return tuple(references)

        return await asyncio.to_thread(upload_artifacts)

    async def discard_attempt(self, task: Task, directory: Path) -> None:
        del task

        await asyncio.to_thread(shutil.rmtree, directory, True)

    async def commit_attempt(self, task: Task, directory: Path) -> None:
        del task

        await asyncio.to_thread(shutil.rmtree, directory, True)
