import pytest

from adapters.artifacts.s3 import (
    S3ArtifactStore,
    S3DecisionArtifacts,
    S3ManifestArtifacts,
    S3PackageArtifacts,
    S3WACZArtifacts,
)
from ports.artifacts import (
    ArtifactStore,
    DecisionArtifacts,
    ManifestArtifacts,
    PackageArtifacts,
    WACZArtifacts,
)


@pytest.mark.parametrize(
    ("adapter", "port"),
    (
        (S3ArtifactStore, ArtifactStore),
        (S3DecisionArtifacts, DecisionArtifacts),
        (S3ManifestArtifacts, ManifestArtifacts),
        (S3PackageArtifacts, PackageArtifacts),
        (S3WACZArtifacts, WACZArtifacts),
    ),
)
def test_s3_adapter_implements_one_port(adapter: type, port: type) -> None:
    assert adapter.__bases__ == (port,)
