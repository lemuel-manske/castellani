import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from crawler import CaptureLimits
from mypy_boto3_dynamodb.client import DynamoDBClient
from support.clock import SimpleClock

from adapters.browser import BrowserPageCapture
from adapters.persistence.dynamodb.capture_tasks import DynamoCaptureTasks


@pytest.fixture
def browser_capture() -> BrowserPageCapture:
    return BrowserPageCapture(
        CaptureLimits(allow_private_networks=True),
    )


@pytest.fixture
def dynamo_capture_tasks(dynamodb: DynamoDBClient) -> DynamoCaptureTasks:
    return DynamoCaptureTasks(dynamodb, 60, clock=SimpleClock(now=100))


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
