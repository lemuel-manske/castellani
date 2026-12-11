from datetime import UTC, datetime
from pathlib import Path

from application.capture.ports.worker import CaptureResult, PageCapture
from domain.capture import Address, Task


class FakePageCapture(PageCapture):
    async def capture(self, task: Task, directory: Path) -> CaptureResult:
        warc = directory / "capture.warc.gz"

        warc.write_bytes(b"warc")

        return CaptureResult(
            address=Address.of("https://example.com"),
            captured_at=datetime(2026, 1, 1, tzinfo=UTC),
            warc_files=(warc,),
            outgoing_links=("https://example.com/next",),
        )
