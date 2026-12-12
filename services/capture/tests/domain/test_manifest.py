from datetime import UTC, datetime

from domain.capture import CrawlManifest


def test_crawl_succeeds_when_manifest_has_a_snapshot() -> None:
    manifest = CrawlManifest(
        id_="manifest-1",
        archive_id="archive-1",
        failed_page_ids=(),
        snapshot_ids=("snapshot-1",),
        warc_artifact_ids=("warc-1",),
        closed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )

    assert manifest.succeded()


def test_crawl_does_not_succeed_without_snapshots() -> None:
    manifest = CrawlManifest(
        id_="manifest-1",
        archive_id="archive-1",
        failed_page_ids=(),
        snapshot_ids=(),
        warc_artifact_ids=("warc-1",),
        closed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )

    assert not manifest.succeded()
