from dataclasses import replace
from datetime import UTC, datetime

import pytest

from domain.capture import CrawlManifest


@pytest.fixture
def manifest() -> CrawlManifest:
    return CrawlManifest(
        id_="manifest-1",
        archive_id="archive-1",
        failed_page_ids=(),
        snapshot_ids=("snapshot-1",),
        warc_artifact_ids=("warc-1",),
        closed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_crawl_succeeds_when_manifest_has_a_snapshot(manifest: CrawlManifest) -> None:
    assert manifest.succeded()


def test_crawl_does_not_succeed_without_snapshots(manifest: CrawlManifest) -> None:
    assert not replace(manifest, snapshot_ids=()).succeded()
