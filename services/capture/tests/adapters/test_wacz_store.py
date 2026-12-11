import hashlib
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3.wacz import S3WACZStore
from domain.capture import WACZ, WACZAlreadyExists, WACZArtifact
from topology.buckets import WACZ_BUCKET


@pytest.mark.integration
async def test_save_persists_artifact(
    s3: S3Client, wacz_store: S3WACZStore, tmp_path: Path
) -> None:
    source = tmp_path / "archive.wacz"
    source.write_bytes(b"wacz contents")

    artifact = await wacz_store.save(source, "archive-1", "manifest-1")

    assert artifact == WACZArtifact(
        id_="archives/archive-1/archive.wacz",
        archive_id="archive-1",
        manifest_id="manifest-1",
        wacz=WACZ(
            hashlib.sha256(b"wacz contents").hexdigest(),
            len(b"wacz contents"),
        ),
    )

    response = s3.head_object(Bucket=WACZ_BUCKET, Key=artifact.id_)

    assert response["ResponseMetadata"]["HTTPStatusCode"] == 200


@pytest.mark.integration
async def test_save_is_idempotent(
    wacz_store: S3WACZStore,
    tmp_path: Path,
) -> None:
    source = tmp_path / "archive.wacz"
    source.write_bytes(b"wacz contents")

    first = await wacz_store.save(source, "archive-1", "manifest-1")
    second = await wacz_store.save(source, "archive-1", "manifest-1")

    assert second == first


@pytest.mark.integration
async def test_save_rejects_different_artifact_for_same_archive(
    wacz_store: S3WACZStore,
    tmp_path: Path,
) -> None:
    source = tmp_path / "archive.wacz"
    source.write_bytes(b"first contents")

    await wacz_store.save(source, "archive-1", "manifest-1")
    source.write_bytes(b"second contents")

    with pytest.raises(WACZAlreadyExists):
        await wacz_store.save(source, "archive-1", "manifest-1")


@pytest.mark.integration
async def test_delete(s3: S3Client, wacz_store: S3WACZStore, tmp_path: Path) -> None:
    source = tmp_path / "archive.wacz"
    source.write_bytes(b"wacz contents")

    deleted = await wacz_store.save(source, "archive-1", "manifest-1")

    await wacz_store.delete("archive-1")

    with pytest.raises(ClientError) as error:
        s3.head_object(Bucket=WACZ_BUCKET, Key=deleted.id_)

    assert error.value.response.get("Error", {}).get("Code") == "404"


@pytest.mark.integration
async def test_save_does_not_replace_another_artifact(
    wacz_store: S3WACZStore,
    tmp_path: Path,
) -> None:
    source1 = tmp_path / "archive1.wacz"
    source2 = tmp_path / "archive2.wacz"
    source1.write_bytes(b"first contents")
    source2.write_bytes(b"second contents")

    artifact1 = await wacz_store.save(source1, "archive-1", "manifest-1")
    artifact2 = await wacz_store.save(source2, "archive-2", "manifest-2")

    assert artifact1 != artifact2

    assert artifact1.archive_id == "archive-1"
    assert artifact2.archive_id == "archive-2"
