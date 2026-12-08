"""配布設定が開発設定と独立し、初期値以外を検出できることを検証する。"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from settings.release_defaults import verify_release_settings, write_release_settings
from settings.settings_manager import EditorSettings, SettingsManager


def test_release_generation_preserves_source_and_resets_existing_output(tmp_path: Path) -> None:
    development = tmp_path / "source"
    development.mkdir()
    original = b'{"backup_folder":"D:/personal","wp_converter_executable":"D:/private.exe"}'
    for name in ("config.json", "settings.json"):
        (development / name).write_bytes(original)
    output = tmp_path / "dist" / "config.json"
    output.parent.mkdir()
    output.write_bytes(original)

    write_release_settings(output)

    assert SettingsManager(output).load() == EditorSettings()
    assert json.loads(output.read_text(encoding="utf-8")) == json.loads(json.dumps(asdict(EditorSettings())))
    assert "personal" not in output.read_text(encoding="utf-8")
    for name in ("config.json", "settings.json"):
        assert (development / name).read_bytes() == original


@pytest.mark.parametrize("change", [
    {"backup_folder": "D:/private"}, {"wp_converter_executable": "../private.exe"},
    {"link_site_domains": ["example.com"]}, {"extra_setting": "personal"},
    {"line_numbers_enabled": 1},
])
def test_release_verification_rejects_nondefaults(tmp_path: Path, change: dict[str, object]) -> None:
    output = tmp_path / "config.json"
    write_release_settings(output)
    load_data = json.loads(output.read_text(encoding="utf-8"))
    output.write_text(json.dumps(load_data | change), encoding="utf-8")
    with pytest.raises(ValueError, match="defaults"):
        verify_release_settings(output)


def test_failed_replace_preserves_original_and_removes_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "config.json"
    original = b'{"keep":"original"}'
    output.write_bytes(original)

    def fail_replace(self: Path, target: Path) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        write_release_settings(output)
    assert output.read_bytes() == original
    assert list(tmp_path.iterdir()) == [output]


def test_build_command_generates_and_verifies_without_local_config(tmp_path: Path) -> None:
    output = tmp_path / "bundle" / "config.json"
    for mode in ("--write", "--verify"):
        result = subprocess.run(
            [sys.executable, "-m", "settings.release_defaults", mode, str(output)],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert result.returncode == 0, result.stderr
    output.write_text("{}", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "settings.release_defaults", "--verify", str(output)],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode != 0
