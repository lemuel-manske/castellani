import asyncio
import shutil
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from support.io import read_gzip_files
from support.recording import PDF, PUBLIC_DOWNLOAD, LocalSite, capture_local_page, replay_page

from crawler.recording import PyWBReplayServer
from crawler.wacz import create_wacz, validate_wacz


@pytest.mark.integration
async def test_replay_returns_successful_response(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/start", tmp_path)
    local_site.stop()

    replay = await replay_page(tmp_path, tmp_path / "replay", capture.final_url)

    assert replay.status_code == 200


@pytest.mark.integration
async def test_replay_executes_page_javascript(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/start", tmp_path)
    local_site.stop()

    replay = await replay_page(tmp_path, tmp_path / "replay", capture.final_url)

    assert replay.page_state == "rendered"


@pytest.mark.integration
async def test_replay_serves_downloaded_resource(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/start", tmp_path)
    local_site.stop()

    replay = await replay_page(tmp_path, tmp_path / "replay", capture.final_url)

    assert replay.download_content == PUBLIC_DOWNLOAD


@pytest.mark.integration
async def test_replay_applies_recorded_stylesheet(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/start", tmp_path)
    local_site.stop()

    replay = await replay_page(tmp_path, tmp_path / "replay", capture.final_url)

    assert "sans-serif" in replay.body_font_family


@pytest.mark.integration
async def test_replay_loads_page_image(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/start", tmp_path)
    local_site.stop()

    replay = await replay_page(tmp_path, tmp_path / "replay", capture.final_url)

    assert replay.image_width == 1


@pytest.mark.integration
async def test_concurrent_captures_replay_only_their_own_pages(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    first_capture, second_capture = await asyncio.gather(
        capture_local_page(f"{local_site.base_url}/capture/first", tmp_path / "first"),
        capture_local_page(f"{local_site.base_url}/capture/second", tmp_path / "second"),
    )
    local_site.stop()

    first_warc = read_gzip_files(first_capture.warc_files)
    second_warc = read_gzip_files(second_capture.warc_files)

    assert b"First capture" in first_warc
    assert b"Second capture" not in first_warc
    assert b"Second capture" in second_warc
    assert b"First capture" not in second_warc

    first_replay = await replay_page(
        tmp_path / "first",
        tmp_path / "first-replay",
        first_capture.final_url,
    )
    second_replay = await replay_page(
        tmp_path / "second",
        tmp_path / "second-replay",
        second_capture.final_url,
    )

    assert (first_replay.page_title, second_replay.page_title) == (
        "First capture",
        "Second capture",
    )


@pytest.mark.integration
async def test_replay_serves_direct_download(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/assets/download.bin", tmp_path)
    local_site.stop()

    replayer = PyWBReplayServer(tmp_path, tmp_path / "replay")

    replay_server = await replayer.start()

    try:
        async with httpx.AsyncClient(trust_env=False) as client:
            response = await client.get(replay_server.replay_url(capture.final_url))

        assert response.status_code == 200
        assert response.content == PUBLIC_DOWNLOAD.encode()
    finally:
        await replay_server.stop()


@pytest.mark.integration
async def test_replay_serves_direct_pdf(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/assets/document.pdf", tmp_path)
    local_site.stop()

    replayer = PyWBReplayServer(tmp_path, tmp_path / "replay")

    replay_server = await replayer.start()

    try:
        async with httpx.AsyncClient(trust_env=False) as client:
            response = await client.get(replay_server.replay_url(capture.final_url))

        assert response.status_code == 200
        assert response.content == PDF
        assert response.headers["content-type"].startswith("application/pdf")
    finally:
        await replay_server.stop()


@pytest.mark.integration
async def test_replay_serves_authenticated_capture_offline(
    authenticated_local_site: LocalSite,
    tmp_path: Path,
) -> None:
    await capture_local_page(
        f"{authenticated_local_site.base_url}/login",
        tmp_path / "login",
    )

    capture = await capture_local_page(
        f"{authenticated_local_site.base_url}/private",
        tmp_path / "private",
        storage_state={
            "cookies": [
                {
                    "name": "session",
                    "value": "ok",
                    "domain": "127.0.0.1",
                    "path": "/",
                }
            ],
            "origins": [],
        },
    )
    authenticated_local_site.stop()

    from crawler.results import BrowserCaptureResult

    assert isinstance(capture, BrowserCaptureResult)

    replay = await replay_page(
        tmp_path / "private",
        tmp_path / "private-replay",
        capture.final_url,
        expected_download="private-archive-download-payload",
        expected_state="private-rendered",
    )

    assert replay.status_code == 200
    assert replay.page_title == "Private authenticated page"
    assert replay.page_state == "private-rendered"
    assert replay.download_content == "private-archive-download-payload"


@pytest.mark.integration
async def test_wacz_can_be_replayed_offline_without_original_site(
    local_site: LocalSite,
    tmp_path: Path,
) -> None:
    capture = await capture_local_page(f"{local_site.base_url}/start", tmp_path / "capture")
    local_site.stop()

    package = tmp_path / "archive.wacz"

    create_wacz(list(capture.warc_files), package)
    validate_wacz(package, [path.name for path in capture.warc_files])

    extracted = tmp_path / "extracted"
    with ZipFile(package) as archive:
        for name in archive.namelist():
            if name.startswith("archive/") and name.endswith(".warc.gz"):
                archive.extract(name, extracted)

    replay_capture_dir = tmp_path / "replay-capture"
    archive_dir = replay_capture_dir / "collections" / "capture" / "archive"
    archive_dir.mkdir(parents=True)
    (replay_capture_dir / "collections" / "capture" / "indexes").mkdir(parents=True)

    await (
        await asyncio.create_subprocess_exec(
            "wb-manager",
            "init",
            "capture",
            cwd=replay_capture_dir,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    ).wait()

    for index, warc in enumerate(sorted((extracted / "archive").glob("*.warc.gz"))):
        shutil.copy2(warc, archive_dir / f"capture-{index}.warc.gz")

    replay = await replay_page(replay_capture_dir, tmp_path / "replay", capture.final_url)

    assert replay.status_code == 200
    assert replay.page_title == "Recorder acceptance page"
    assert replay.page_state == "rendered"
    assert replay.download_content == PUBLIC_DOWNLOAD
