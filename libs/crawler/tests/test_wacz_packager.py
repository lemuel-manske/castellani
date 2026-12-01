from pathlib import Path
from zipfile import ZipFile

import pytest
from support.wacz import warc_bytes

from crawler.wacz import create_wacz, validate_wacz


def test_create_and_validate_wacz(tmp_path: Path) -> None:
    warc = tmp_path / "capture.warc.gz"
    warc.write_bytes(warc_bytes())

    package = tmp_path / "package.wacz"
    create_wacz([warc], package)

    with ZipFile(package) as archive:
        assert "archive/capture.warc.gz" in archive.namelist()
        assert "indexes/index.cdx.gz" in archive.namelist()

    validate_wacz(package, ["capture.warc.gz"])


def test_validate_wacz_rejects_missing_archive_entry(tmp_path: Path) -> None:
    warc = tmp_path / "capture.warc.gz"
    warc.write_bytes(warc_bytes())

    package = tmp_path / "package.wacz"
    create_wacz([warc], package)

    with pytest.raises(RuntimeError, match="archive entries do not match"):
        validate_wacz(package, ["other.warc.gz"])


def test_create_wacz_rejects_broken_warc_input(tmp_path: Path) -> None:
    broken = tmp_path / "broken.warc.gz"
    broken.write_bytes(b"not-a-warc\n")

    package = tmp_path / "broken.wacz"
    with pytest.raises(RuntimeError):
        create_wacz([broken], package)

    assert not package.exists()
    assert not package.with_name(".broken.wacz.tmp").exists()


def test_create_wacz_does_not_leave_partial_output_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    warc = tmp_path / "capture.warc.gz"
    warc.write_bytes(warc_bytes())

    package = tmp_path / "package.wacz"

    from crawler import wacz as wacz_module

    def fail_run(_: list[str]) -> int:
        package.with_name(".package.wacz.tmp").write_bytes(b"partial")

        return 1

    monkeypatch.setattr(wacz_module, "run", fail_run)

    with pytest.raises(RuntimeError):
        create_wacz([warc], package)

    assert not package.exists()
    assert not package.with_name(".package.wacz.tmp").exists()
