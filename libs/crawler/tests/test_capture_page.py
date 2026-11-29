from pathlib import Path

import pytest

from crawler.links import extract_links
from crawler.page import capture_page, raise_if_auth_rejected
from crawler.results import (
    AuthRejected,
    CaptureFailureCode,
    DiscoveredLinkLimitExceeded,
    InvalidCaptureURL,
)


@pytest.mark.asyncio
async def test_capture_rejects_non_http_urls(tmp_path: Path) -> None:
    with pytest.raises(
        InvalidCaptureURL,
        match="capture URL must be an absolute HTTP or HTTPS URL without credentials",
    ) as error:
        await capture_page("file:///etc/passwd", tmp_path)

    assert error.value.reason_code == CaptureFailureCode.INVALID_URL


@pytest.mark.asyncio
async def test_capture_rejects_malformed_http_urls(tmp_path: Path) -> None:
    with pytest.raises(
        InvalidCaptureURL,
        match="capture URL must be an absolute HTTP or HTTPS URL without credentials",
    ) as error:
        await capture_page("http://[", tmp_path)

    assert error.value.reason_code == CaptureFailureCode.INVALID_URL


@pytest.mark.parametrize("status_code", [401, 403])
def test_capture_detects_authentication_rejection(status_code: int) -> None:
    with pytest.raises(AuthRejected) as error:
        raise_if_auth_rejected(status_code)

    assert error.value.reason_code == CaptureFailureCode.AUTH_REJECTED


def test_capture_accepts_ordinary_success_status_codes() -> None:
    assert raise_if_auth_rejected(200) is None


def test_extract_links_rejects_excessive_discovery() -> None:
    html = '<a href="/one">One</a><a href="/two">Two</a>'

    with pytest.raises(DiscoveredLinkLimitExceeded, match="discovered-link limit") as error:
        extract_links(html, "https://example.org/", max_links=1)

    assert error.value.reason_code == CaptureFailureCode.DISCOVERED_LINK_LIMIT_EXCEEDED
