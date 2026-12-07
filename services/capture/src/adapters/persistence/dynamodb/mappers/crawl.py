from typing import Any

from domain.capture.crawl import ADMISSION_OPEN, StartedCrawl

from ..codec import encode_item
from ..records import RunRecord


def started_crawl_from_record(record: RunRecord) -> StartedCrawl:
    if record.admission != ADMISSION_OPEN:
        raise ValueError("crawl admission is closed")

    if (
        record.seed_url is None
        or record.max_depth is None
        or record.max_pages is None
        or record.outstanding_pages is None
        or record.created_at is None
    ):
        raise RuntimeError("DynamoDB run record has incomplete crawl facts")

    return StartedCrawl(
        archive_id=record.archive_id,
        seed_url=record.seed_url,
        max_depth=record.max_depth,
        max_pages=record.max_pages,
        admitted_pages=record.admitted_pages,
        outstanding_pages=record.outstanding_pages,
        completed_pages=record.completed_pages,
        failed_pages=record.failed_pages,
        created_at=record.created_at,
        allowed_origins=record.allowed_origins,
        collection_id=record.collection_id,
        normalizer_version=record.normalizer_version,
    )


def started_crawl_item(crawl: StartedCrawl) -> dict[str, Any]:
    facts: dict[str, object] = {
        "archiveId": crawl.archive_id,
        "admission": ADMISSION_OPEN,
        "seedUrl": crawl.seed_url,
        "maxDepth": crawl.max_depth,
        "maxPages": crawl.max_pages,
        "admittedPages": crawl.admitted_pages,
        "outstandingPages": crawl.outstanding_pages,
        "completedPages": crawl.completed_pages,
        "failedPages": crawl.failed_pages,
        "createdAt": crawl.created_at,
        "updatedAt": crawl.created_at,
    }

    if crawl.collection_id is not None:
        facts["collectionId"] = crawl.collection_id

    if crawl.allowed_origins:
        facts["allowedOrigins"] = set(crawl.allowed_origins)

    if crawl.normalizer_version is not None:
        facts["normalizerVersion"] = crawl.normalizer_version

    return encode_item(facts)
