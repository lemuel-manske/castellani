from typing import Any

from domain.capture import (
    AUTH_CHOICE_CONTINUE,
    AUTH_CHOICE_RENEW,
    AUTH_WAIT_STATUS,
    ArchivePage,
    AuthWait,
    PageListing,
    SnapshotReference,
)


def archive_page_json(page: ArchivePage) -> dict[str, Any]:
    result: dict[str, Any] = {"url": page.url, "status": page.status}

    if page.snapshot_id is not None:
        result["snapshotId"] = page.snapshot_id

    if page.error_code is not None:
        result["errorCode"] = page.error_code

    if page.captured_at is not None:
        result["capturedAt"] = page.captured_at

    if page.outcome_code is not None:
        result["outcomeCode"] = page.outcome_code

    if page.missing_resources:
        result["missingResources"] = list(page.missing_resources)

    return result


def page_listing_json(listing: PageListing) -> dict[str, Any]:
    result: dict[str, Any] = {
        "items": [archive_page_json(item) for item in listing.items],
    }

    if listing.next_cursor is not None:
        result["nextCursor"] = listing.next_cursor

    return result


def auth_wait_json(wait: AuthWait | None) -> dict[str, Any]:
    if wait is None:
        return {"status": "NONE"}

    return {
        "archiveId": wait.archive_id,
        "status": AUTH_WAIT_STATUS,
        "authGeneration": wait.auth_generation,
        "seedUrl": wait.seed_url,
        "pages": [{"url": page.url, "reasonCode": page.reason_code} for page in wait.pages],
        "choices": [AUTH_CHOICE_RENEW, AUTH_CHOICE_CONTINUE],
    }


def snapshot_reference_json(snapshot: SnapshotReference) -> dict[str, Any]:
    result: dict[str, Any] = {
        "archiveId": snapshot.archive_id,
        "snapshotId": snapshot.snapshot_id,
        "url": snapshot.url,
        "capturedAt": snapshot.captured_at,
    }

    if snapshot.final_url:
        result["finalUrl"] = snapshot.final_url

    if snapshot.content_type is not None:
        result["contentType"] = snapshot.content_type

    return result
