from pathlib import Path

import pytest

from adapters.browser import BrowserPageCapture
from domain.capture import Address


@pytest.mark.integration
async def test_capture_finds_page_links(
    browser_capture: BrowserPageCapture, capture_site: str, tmp_path: Path
) -> None:
    result = await browser_capture.capture(Address.of(capture_site), tmp_path)

    assert result.outgoing_links == (f"{capture_site}next",)


@pytest.mark.integration
async def test_capture_creates_warc(
    browser_capture: BrowserPageCapture, capture_site: str, tmp_path: Path
) -> None:
    result = await browser_capture.capture(Address.of(capture_site), tmp_path)

    assert len(result.warc_files) > 0

    assert all(path.is_file() for path in result.warc_files)
