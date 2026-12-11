from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
import pytest
from dishka import (
    Provider,
    Scope,
    make_async_container,
    provide,  # pyright: ignore[reportUnknownVariableType]
)
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from application.capture.archive_retrieval import ArchiveRetrieval
from capture.api.metadata import router
from domain.capture import Address, Page, PageStore, Snapshot, SnapshotStore


class Pages(PageStore):
    def __init__(self) -> None:
        self.requests: list[tuple[str, int, str | None]] = []

    async def get_all(self, archive_id: str, limit: int, cursor: str | None) -> list[Page]:
        self.requests.append((archive_id, limit, cursor))
        return []


class Snapshots(SnapshotStore):
    async def get(self, archive_id: str, snapshot_id: str) -> Snapshot | None:
        if (archive_id, snapshot_id) != ("archive-1", "snapshot-1"):
            return None
        return Snapshot(
            id_="snapshot-1",
            page_id="page-1",
            archive_id="archive-1",
            capture_attempt_id="attempt-1",
            captured_at=datetime(2026, 1, 1, tzinfo=UTC),
            address=Address.of("https://example.org/"),
            warc_artifact_ids=(),
        )


class MetadataTestProvider(Provider):
    scope = Scope.APP

    def __init__(self, pages: Pages) -> None:
        super().__init__()
        self.pages = pages

    @provide
    def provide_pages(self) -> PageStore:
        return self.pages

    @provide
    def provide_snapshots(self) -> SnapshotStore:
        return Snapshots()

    retrieval = provide(ArchiveRetrieval)


@pytest.fixture
def pages() -> Pages:
    return Pages()


@pytest.fixture
async def client(pages: Pages) -> AsyncIterator[httpx.AsyncClient]:
    application = FastAPI()
    application.include_router(router)
    container = make_async_container(MetadataTestProvider(pages))
    setup_dishka(container, application)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://test"
        ) as client:
            yield client
    finally:
        await container.close()


async def test_page_listing_uses_injected_store(
    client: httpx.AsyncClient, pages: Pages
) -> None:
    response = await client.get("/archives/archive-1/pages?limit=10&cursor=next")
    assert pages.requests == [("archive-1", 10, "next")]
    assert response.status_code == 200


async def test_snapshot_is_returned_by_injected_store(client: httpx.AsyncClient) -> None:
    response = await client.get("/archives/archive-1/snapshots/snapshot-1")
    assert response.json()["url"] == "https://example.org/"


async def test_missing_snapshot_returns_not_found(client: httpx.AsyncClient) -> None:
    response = await client.get("/archives/archive-1/snapshots/missing")
    assert response.status_code == 404


async def test_invalid_page_limit_returns_bad_request(client: httpx.AsyncClient) -> None:
    response = await client.get("/archives/archive-1/pages?limit=0")
    assert response.status_code == 400
