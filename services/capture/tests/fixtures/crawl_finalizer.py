import pytest

from application.capture.archive_finalization import ArchiveManifestFinalizer
from application.capture.ports.runtime import CrawlFinalizer
from domain.capture.manifest import ManifestArtifactsStore, ManifestRepositoryStore


@pytest.fixture
def crawl_finalizer(
    finalization_repository: ManifestRepositoryStore,
    manifest_artifacts: ManifestArtifactsStore,
) -> CrawlFinalizer:
    return ArchiveManifestFinalizer(
        artifacts=manifest_artifacts,
        repository=finalization_repository,
    )
