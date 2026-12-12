from pathlib import Path

from crawler import CaptureLimits, capture_page

from application.capture.ports.worker import CaptureResult, PageCapture
from domain.capture import Address


class BrowserPageCapture(PageCapture):
    def __init__(self, limits: CaptureLimits | None = None) -> None:
        self.limits = limits if limits is not None else CaptureLimits()

    async def capture(self, address: Address, directory: Path) -> CaptureResult:
        result = await capture_page(address.fetch_url, directory, limits=self.limits)

        return CaptureResult(
            address=Address.of(result.final_url),
            captured_at=result.captured_at,
            warc_files=result.warc_files,
            outgoing_links=result.discovered_urls,
            missing_resources=result.blocked_urls,
        )
