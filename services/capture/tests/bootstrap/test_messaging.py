from collections.abc import AsyncIterator
from typing import cast

import pytest
from aio_pika.abc import AbstractChannel, AbstractExchange, AbstractRobustConnection
from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from application.capture.archive_decisions import ArchiveDecisionProcessor
from application.capture.archive_finalization import PendingManifestProcessor
from application.capture.archive_preparation import ArchivePackager
from application.capture.outbox import OutboxDispatcher
from application.capture.page_tasks import PageTaskProcessor
from application.capture.start_crawls import StartCrawlProcessor
from bootstrap import create_container, providers
from capture.api.health import router
from capture.runtime import CaptureRuntime
from capture.settings import CaptureSettings
from ports.messaging import MessagePublisher
from topology.messaging import CAPTURE_EXCHANGE_NAME, EVENTS_EXCHANGE_NAME


@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch) -> "Connection":
    connection = Connection()

    async def connect(url: str) -> AbstractRobustConnection:
        connection.urls.append(url)

        return cast(AbstractRobustConnection, connection)

    monkeypatch.setattr(providers.aio_pika, "connect_robust", connect)

    return connection


@pytest.fixture
async def container(connection: "Connection") -> AsyncIterator[AsyncContainer]:
    container = create_container(
        CaptureSettings(
            aws_region="us-east-1",
            aws_access_key_id="capture",
            aws_secret_access_key="capture",
            dynamodb_endpoint_url="http://localhost:8000",
            rabbitmq_url="amqp://capture:password@localhost/",
            s3_endpoint_url="http://localhost:9000",
        ),
    )

    try:
        yield container
    finally:
        await container.close()


async def test_connection_is_shared(
    container: AsyncContainer,
    connection: "Connection",
) -> None:
    first = await container.get(AbstractRobustConnection)
    second = await container.get(AbstractRobustConnection)

    assert (first is second, first is connection, connection.urls) == (
        True,
        True,
        ["amqp://capture:password@localhost/"],
    )


async def test_publisher_is_started_once(
    container: AsyncContainer,
    connection: "Connection",
) -> None:
    first = await container.get(MessagePublisher)
    second = await container.get(MessagePublisher)

    assert (first is second, connection.channel_options, connection.exchanges) == (
        True,
        [(True, True)],
        [CAPTURE_EXCHANGE_NAME, EVENTS_EXCHANGE_NAME],
    )


async def test_runtime_receives_application_dependencies(
    container: AsyncContainer,
) -> None:
    runtime = await container.get(CaptureRuntime)

    assert (
        runtime.page_processor,
        runtime.start_processor,
        runtime.packager,
        runtime.decision_processor,
        runtime.dispatcher,
        runtime.pending_manifest_processor,
    ) == (
        await container.get(PageTaskProcessor),
        await container.get(StartCrawlProcessor),
        await container.get(ArchivePackager),
        await container.get(ArchiveDecisionProcessor),
        await container.get(OutboxDispatcher),
        await container.get(PendingManifestProcessor),
    )


async def test_publisher_closes_before_connection(
    container: AsyncContainer,
    connection: "Connection",
) -> None:
    await container.get(MessagePublisher)

    await container.close()

    assert connection.closed == ["channel", "connection"]


async def test_stopping_runtime_keeps_injected_messaging_open(
    container: AsyncContainer,
    connection: "Connection",
) -> None:
    runtime = await container.get(CaptureRuntime)

    await runtime.stop()

    assert connection.closed == []


async def test_failed_publisher_start_closes_channel(
    container: AsyncContainer,
    connection: "Connection",
) -> None:
    connection.exchange_error = RuntimeError("exchange is missing")

    with pytest.raises(RuntimeError, match="^exchange is missing$"):
        await container.get(MessagePublisher)

    await container.close()

    assert connection.closed == ["channel", "connection"]


async def test_readiness_receives_runtime_from_dishka(container: AsyncContainer) -> None:
    app = FastAPI()
    app.include_router(router)
    setup_dishka(container, app)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://capture") as client:
        response = await client.get("/health/ready")

    assert (response.status_code, response.json()) == (
        503,
        {"detail": "Capture runtime is not ready"},
    )


class Connection:
    def __init__(self) -> None:
        self.urls: list[str] = []
        self.channel_options: list[tuple[bool, bool]] = []
        self.exchanges: list[str] = []
        self.closed: list[str] = []
        self.exchange_error: Exception | None = None
        self.publisher_channel = Channel(self)

    async def channel(
        self,
        *,
        publisher_confirms: bool,
        on_return_raises: bool,
    ) -> AbstractChannel:
        self.channel_options.append((publisher_confirms, on_return_raises))

        return cast(AbstractChannel, self.publisher_channel)

    async def close(self) -> None:
        self.closed.append("connection")


class Channel:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.is_closed = False

    async def get_exchange(self, name: str) -> AbstractExchange:
        if self.connection.exchange_error is not None:
            raise self.connection.exchange_error

        self.connection.exchanges.append(name)

        return cast(AbstractExchange, object())

    async def close(self) -> None:
        self.is_closed = True
        self.connection.closed.append("channel")
