import hashlib
from pathlib import Path

import pytest
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3.warc import S3WARCStore
from domain.capture import (
    WARCArtifactIntegrityError,
)
from topology.buckets import WARC_BUCKET

CONTENT = b"captured WARC bytes"


@pytest.mark.integration
async def test_download_returns_verified_bytes(
    s3: S3Client, warc_store: S3WARCStore, tmp_path: Path
) -> None:
    s3.put_object(
        Bucket=WARC_BUCKET,
        Key="warc-1",
        Body=CONTENT,
        Metadata={"sha256": hashlib.sha256(CONTENT).hexdigest()},
    )

    dest = tmp_path / "artifact.warc.gz"

    assert await warc_store.download("warc-1", dest) == dest
    assert dest.read_bytes() == CONTENT


@pytest.mark.integration
async def test_download_rejects_digest_mismatch(
    s3: S3Client, warc_store: S3WARCStore, tmp_path: Path
) -> None:
    s3.put_object(Bucket=WARC_BUCKET, Key="warc-1", Body=CONTENT, Metadata={"sha256": "0" * 64})

    with pytest.raises(WARCArtifactIntegrityError):
        await warc_store.download("warc-1", tmp_path / "artifact")


@pytest.mark.integration
async def test_download_rejects_missing_digest_metadata(
    s3: S3Client, warc_store: S3WARCStore, tmp_path: Path
) -> None:
    s3.put_object(Bucket=WARC_BUCKET, Key="warc-1", Body=CONTENT)

    with pytest.raises(WARCArtifactIntegrityError):
        await warc_store.download("warc-1", tmp_path / "artifact")


@pytest.mark.integration
async def test_failed_verification_does_not_replace_destination(
    s3: S3Client, warc_store: S3WARCStore, tmp_path: Path
) -> None:
    s3.put_object(Bucket=WARC_BUCKET, Key="warc-1", Body=CONTENT, Metadata={"sha256": "0" * 64})

    dest = tmp_path / "artifact"
    dest.write_bytes(b"existing")

    with pytest.raises(WARCArtifactIntegrityError):
        await warc_store.download("warc-1", dest)

    assert dest.read_bytes() == b"existing"


@pytest.mark.integration
async def test_failed_verification_removes_temporary_file(
    s3: S3Client, warc_store: S3WARCStore, tmp_path: Path
) -> None:
    s3.put_object(Bucket=WARC_BUCKET, Key="warc-1", Body=CONTENT, Metadata={"sha256": "0" * 64})

    with pytest.raises(WARCArtifactIntegrityError):
        await warc_store.download("warc-1", tmp_path / "artifact")

    assert list(tmp_path.iterdir()) == []


@pytest.mark.integration
async def test_save_returns_artifact_with_digest_and_size(
    warc_store: S3WARCStore, tmp_path: Path
) -> None:
    source = tmp_path / "capture.warc.gz"
    source.write_bytes(b"warc contents")

    artifact = await warc_store.save(source, "archive-1")

    assert artifact.warc.digest == hashlib.sha256(b"warc contents").hexdigest()
    assert artifact.warc.content_length == len(b"warc contents")


@pytest.mark.integration
async def test_saved_artifact_can_be_downloaded(warc_store: S3WARCStore, tmp_path: Path) -> None:
    source = tmp_path / "capture.warc.gz"
    source.write_bytes(b"warc contents")
    artifact = await warc_store.save(source, "archive-1")
    destination = tmp_path / "download.warc.gz"

    await warc_store.download(artifact.id_, destination)

    assert destination.read_bytes() == b"warc contents"


@pytest.mark.integration
async def test_save_is_idempotent(warc_store: S3WARCStore, tmp_path: Path) -> None:
    source = tmp_path / "capture.warc.gz"
    source.write_bytes(b"warc contents")

    first = await warc_store.save(source, "archive-1")
    second = await warc_store.save(source, "archive-1")

    assert second == first


@pytest.mark.integration
async def test_save_rejects_conflicting_existing_object(
    s3: S3Client, warc_store: S3WARCStore, tmp_path: Path
) -> None:
    source = tmp_path / "capture.warc.gz"
    source.write_bytes(b"warc contents")

    digest = hashlib.sha256(b"warc contents").hexdigest()

    s3.put_object(
        Bucket=WARC_BUCKET,
        Key=f"archives/archive-1/{digest}.warc.gz",
        Body=b"different contents",
        Metadata={"sha256": "0" * 64},
    )

    with pytest.raises(WARCArtifactIntegrityError):
        await warc_store.save(source, "archive-1")
