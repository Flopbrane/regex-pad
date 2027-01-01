"""初期フォルダーの解決と、実際の開く画面・設定保存の連携を検証する。"""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog

from config import resolve_default_open_folder
from main import MainWindow
from settings.settings_manager import SettingsManager


@pytest.mark.parametrize("value", ["", "   ", "missing", "\x00"])
def test_invalid_folder_uses_dialog_default(tmp_path: Path, value: str) -> None:
    assert resolve_default_open_folder(value, tmp_path) == ""


def test_folder_is_resolved_relative_to_config(tmp_path: Path) -> None:
    folder = tmp_path / "教材"
    folder.mkdir()
    assert resolve_default_open_folder("教材", tmp_path) == str(folder)
    assert resolve_default_open_folder(str(folder), tmp_path) == str(folder)
    load_file_path = tmp_path / "article.md"
    load_file_path.touch()
    assert resolve_default_open_folder(str(load_file_path), tmp_path) == ""


@pytest.mark.parametrize("value", [None, 123, [], {}])
def test_wrong_setting_type_uses_default(tmp_path: Path, value: object) -> None:
    load_file_path = tmp_path / "config.json"
    load_file_path.write_text(json.dumps({"default_open_folder": value}), encoding="utf-8")
    assert SettingsManager(load_file_path).load().default_open_folder == ""


@pytest.mark.parametrize("configured", [True, False])
def test_open_dialog_and_saved_settings_keep_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, configured: bool,
) -> None:
    app = QApplication.instance() or QApplication([])
    load_file_path = tmp_path / "config.json"
    folder = str(tmp_path) if configured else ""
    load_file_path.write_text(json.dumps({"default_open_folder": folder}), encoding="utf-8")
    window = MainWindow(settings_path=load_file_path, restore_unsaved_backup=False)
    captured: list[str] = []

    def choose(_parent: object, _title: str, directory: str) -> tuple[str, str]:
        captured.append(directory)
        return "", ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    monkeypatch.setattr(window, "_autosave_before_risky_operation", lambda: True)
    try:
        window.open_file()
        window._save_settings()
        assert captured == [folder]
        assert SettingsManager(load_file_path).load().default_open_folder == folder
    finally:
        window.close()
    assert app is not None
