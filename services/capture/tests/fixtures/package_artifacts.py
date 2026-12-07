import pytest
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3 import S3PackageArtifacts
from domain.capture.package import PackageArtifactsStore


@pytest.fixture
def package_artifacts(s3: S3Client) -> PackageArtifactsStore:
    return S3PackageArtifacts(s3)
