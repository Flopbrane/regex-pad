"""Local build labels and Windows version resource contracts."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
from PyInstaller.utils.win32 import versioninfo

from build_metadata import label_distribution, version_resource


def test_rc_windows_version_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "version.txt"
    resource = str(version_resource("1.14.2-rc"))
    path.write_text(resource, encoding="utf-8")
    loaded = cast(Any, versioninfo).load_version_info_from_text_file(str(path))
    assert "1.14.2-rc" in str(loaded)
    assert "ProductVersion" in str(loaded)


@pytest.mark.parametrize("version", ["invalid", "1.2", "1.2.3;code", "65536.1.1"])
def test_invalid_build_version_is_rejected(version: str) -> None:
    with pytest.raises(ValueError):
        version_resource(version)


def test_local_build_labels_only_copied_documentation(tmp_path: Path) -> None:
    for name in ("readme.txt", "readme_jp.txt", "howtouse.txt", "howtouse_jp.txt"):
        (tmp_path / name).write_text("RegexPad\nVer.1.14.2\nOther text\n", encoding="utf-8")
    license_path = tmp_path / "LICENSE.txt"
    license_path.write_bytes(b"unchanged license")
    label_distribution(tmp_path, "1.14.2-rc", True)
    metadata = json.loads((tmp_path / "BUILD_INFO.json").read_text(encoding="utf-8"))
    assert metadata["version"] == "1.14.2-rc" and metadata["local_build_only"]
    for name in ("readme.txt", "readme_jp.txt", "howtouse.txt", "howtouse_jp.txt"):
        output = (tmp_path / name).read_text(encoding="utf-8")
        assert "Ver.1.14.2-rc" in output and "Qt is not patched" in output
        assert "Other text" in output
    assert license_path.read_bytes() == b"unchanged license"


def test_incomplete_distribution_changes_no_documents(tmp_path: Path) -> None:
    path = tmp_path / "readme.txt"
    path.write_bytes(b"preserved")
    with pytest.raises(ValueError):
        label_distribution(tmp_path, "1.14.2-rc", True)
    assert path.read_bytes() == b"preserved" and not (tmp_path / "BUILD_INFO.json").exists()
