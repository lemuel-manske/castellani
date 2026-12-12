import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from crawler import CaptureLimits
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock

from adapters.browser import BrowserPageCapture
from adapters.persistence.dynamodb.capture_tasks import DynamoCaptureTasks
from adapters.persistence.dynamodb.task import DynamoTaskStore
from domain.capture import TASK_RUNNING, URL, Address, CaptureClaim, Snapshot
from topology.tables import TASK_TABLE


@pytest.fixture
def browser_capture() -> BrowserPageCapture:
    return BrowserPageCapture(
        CaptureLimits(allow_private_networks=True),
    )


@pytest.fixture
def capture_clock() -> SimpleClock:
    return SimpleClock(now=100)


@pytest.fixture
def dynamo_capture_tasks(
    dynamodb: DynamoDBClient, capture_clock: SimpleClock
) -> DynamoCaptureTasks:
    return DynamoCaptureTasks(dynamodb, 60, clock=capture_clock)


@pytest.fixture
def task_store(dynamodb: DynamoDBClient) -> DynamoTaskStore:
    return DynamoTaskStore(dynamodb)


@pytest.fixture
def active_capture_claim(dynamodb: DynamoDBClient) -> CaptureClaim:
    claim = CaptureClaim(
        archive_id="archive",
        page_id=URL.of("https://example.com"),
        attempt_id="attempt",
        fence=1,
        lease_until=120,
    )

    dynamodb.put_item(
        TableName=TASK_TABLE,
        Item={
            "archive_id": {"S": claim.archive_id},
            "url_key": {"S": claim.page_id.key},
            "depth": {"N": "0"},
            "status": {"S": TASK_RUNNING},
            "attempt_id": {"S": claim.attempt_id},
            "fence": {"N": "1"},
            "lease_until": {"N": "120"},
        },
    )

    return claim


@pytest.fixture
def captured_snapshot(active_capture_claim: CaptureClaim) -> Snapshot:
    return Snapshot(
        id_="snapshot",
        page_id=active_capture_claim.page_id,
        archive_id=active_capture_claim.archive_id,
        attempt_id=active_capture_claim.attempt_id,
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        address=Address.of("https://example.com"),
        warc_artifact_ids=("warc-1",),
    )


@pytest.fixture
def capture_site() -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            content = b'<html><body><a href="/next">Next</a></body></html>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
