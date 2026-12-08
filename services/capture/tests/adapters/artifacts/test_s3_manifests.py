import hashlib

import pytest
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3 import S3ManifestArtifacts
from domain.capture import ArtifactReference, artifacts
from topology.buckets import ARCHIVE_ARTIFACTS_BUCKET, ARCHIVE_MANIFESTS_BUCKET

pytestmark = pytest.mark.integration


async def test_read_manifest(
    s3: S3Client,
) -> None:
    key = "manifests/archive-1/manifest.json"
    body = b'{"archive_id":"archive-1"}'

    s3.put_object(Bucket=ARCHIVE_MANIFESTS_BUCKET, Key=key, Body=body)
    s3.put_object(Bucket=ARCHIVE_ARTIFACTS_BUCKET, Key=key, Body=b"not a manifest")

    assert await S3ManifestArtifacts(s3).read_manifest(key) == (
        body,
        artifacts.ArtifactReference(
            bucket=ARCHIVE_MANIFESTS_BUCKET,
            key=key,
            sha256=hashlib.sha256(body).hexdigest(),
            size_bytes=len(body),
        ),
    )
