import pytest

from adapters.artifacts.s3 import (
    S3AttemptStore,
    S3DecisionArtifacts,
    S3ManifestArtifacts,
    S3PackageArtifacts,
    S3WACZArtifacts,
)
from domain.capture.archive import WACZArtifactsStore
from domain.capture.capture import CaptureAttemptStore
from domain.capture.manifest import ManifestArtifactsStore
from domain.capture.package import ArchiveDecisionStore, PackageArtifactsStore


@pytest.mark.parametrize(
    ("adapter", "port"),
    (
        (S3AttemptStore, CaptureAttemptStore),
        (S3DecisionArtifacts, ArchiveDecisionStore),
        (S3ManifestArtifacts, ManifestArtifactsStore),
        (S3PackageArtifacts, PackageArtifactsStore),
        (S3WACZArtifacts, WACZArtifactsStore),
    ),
)
def test_s3_adapter_implements_one_port(adapter: type, port: type) -> None:
    assert adapter.__bases__ == (port,)
