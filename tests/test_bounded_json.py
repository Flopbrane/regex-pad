"""Resource limits reject input without changing portable files."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from fileio.bounded_json import (
    MAX_JSON_BYTES,
    MAX_JSON_ITEMS,
    JsonLimitError,
    bounded_json_loads,
    read_json,
)
from macro.macro_parser import MacroJsonParseError, MacroParser
from settings.settings_manager import EditorSettings, SettingsManager
from settings.shortcut_settings import ShortcutSettingsError, load_shortcut_settings


@pytest.mark.parametrize("text", ["[" * 65 + "0" + "]" * 65,
                                 json.dumps([0] * (MAX_JSON_ITEMS + 1)),
                                 json.dumps("a" * (1024 * 1024 + 1))], ids=["deep", "wide", "long"])
def test_limits_reject_deep_wide_and_long_json(text: str) -> None:
    with pytest.raises(JsonLimitError):
        bounded_json_loads(text)


def test_escaped_brackets_inside_strings_do_not_count_as_nesting() -> None:
    value = {'key': '\\"' + "[" * 100 + "}" * 100}
    assert bounded_json_loads(json.dumps(value)) == value


@pytest.mark.parametrize("text", ['{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'])
def test_ambiguous_or_nonstandard_json_is_rejected(text: str) -> None:
    with pytest.raises(ValueError):
        bounded_json_loads(text)


def test_bounded_file_read_preserves_large_input(tmp_path: Path) -> None:
    path = tmp_path / "large.json"
    original = b" " * (MAX_JSON_BYTES + 1)
    path.write_bytes(original)
    with pytest.raises(JsonLimitError):
        read_json(path)
    assert path.read_bytes() == original


def test_existing_resource_dictionaries_are_within_limits() -> None:
    for folder in ("dictionaries", "resources"):
        for path in Path(folder).glob("*.json"):
            read_json(path)


def test_rejected_macro_and_shortcuts_report_domain_errors(tmp_path: Path) -> None:
    text = "[" * 65 + "0" + "]" * 65
    with pytest.raises(MacroJsonParseError):
        MacroParser.parse(text)
    path = tmp_path / "shortcuts.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ShortcutSettingsError):
        load_shortcut_settings(path)
    assert path.read_text(encoding="utf-8") == text


def test_rejected_settings_load_does_not_write_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    text = "[" * 65 + "0" + "]" * 65
    path.write_text(text, encoding="utf-8")
    assert SettingsManager(path).load().language_code == "ja"
    assert path.read_text(encoding="utf-8") == text


def test_saving_fallback_settings_preserves_rejected_original(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    original = b"[" * 65 + b"0" + b"]" * 65
    path.write_bytes(original)
    manager = SettingsManager(path)
    manager.load()
    manager.save(**asdict(EditorSettings()))
    assert manager.rejected_settings_backup is not None
    assert manager.rejected_settings_backup.read_bytes() == original
    manager.save(**asdict(EditorSettings()))
    assert len(list(tmp_path.glob("settings.json.rejected-*.bak"))) == 1


def test_backup_failure_never_overwrites_rejected_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import settings.settings_manager as module
    path = tmp_path / "settings.json"
    path.write_bytes(b"invalid original")
    manager = SettingsManager(path)
    manager.load()
    def fail(*args, **kwargs):
        raise OSError("fixture disk unavailable")
    monkeypatch.setattr(module.shutil, "copyfileobj", fail)
    with pytest.raises(OSError):
        manager.save(**asdict(EditorSettings()))
    assert path.read_bytes() == b"invalid original"
    assert not list(tmp_path.glob("*.bak"))
