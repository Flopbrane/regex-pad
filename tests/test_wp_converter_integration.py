"""Independent wp-conv path registration; no real executable is launched."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialog

from dialogs.options_dialog import OptionsDialog
from integrations.wp_converter import launch_converter, resolve_converter_executable
from main import MainWindow
from settings.settings_manager import EditorSettings, SettingsManager


@pytest.fixture
def app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def test_path_setting_round_trip_and_legacy_default(tmp_path: Path) -> None:
    manager = SettingsManager(tmp_path / "settings.json")
    assert manager.load().wp_converter_executable == ""
    values = asdict(EditorSettings(wp_converter_executable="../wp-conv/wp-converter.exe"))
    manager.save(**values)
    assert manager.load().wp_converter_executable == "../wp-conv/wp-converter.exe"


def test_relative_path_is_based_on_application_folder(tmp_path: Path) -> None:
    tool = tmp_path / "wp conv" / "wp-convertor.EXE"
    tool.parent.mkdir()
    tool.write_bytes(b"MZ-test-placeholder-not-executable")
    assert resolve_converter_executable("wp conv/wp-convertor.EXE", tmp_path) == tool.resolve()
    assert resolve_converter_executable(str(tool), tmp_path / "elsewhere") == tool.resolve()


@pytest.mark.parametrize("configured_path", ["", "missing.exe", "script.bat", "directory.exe"])
def test_invalid_executable_paths_do_not_launch(tmp_path: Path, configured_path: str) -> None:
    (tmp_path / "script.bat").write_text("echo never run", encoding="utf-8")
    (tmp_path / "directory.exe").mkdir()
    with pytest.raises((OSError, ValueError)):
        resolve_converter_executable(configured_path, tmp_path)


def test_launch_uses_exact_executable_and_argument_list_without_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = tmp_path / "with spaces" / "wp-conv.exe"
    tool.parent.mkdir()
    tool.write_bytes(b"MZ-test-placeholder-not-executable")
    calls: list[tuple[str, list[str], str]] = []

    def start(program: str, arguments: list[str], working_directory: str) -> tuple[bool, int]:
        calls.append((program, arguments, working_directory))
        return True, 1234

    monkeypatch.setattr("integrations.wp_converter.QProcess.startDetached", start)
    assert launch_converter(str(tool), tmp_path)
    assert calls == [(str(tool.resolve()), ["--gui"], str(tool.parent.resolve()))]
    monkeypatch.setattr("integrations.wp_converter.QProcess.startDetached", lambda *args: (False, 0))
    assert not launch_converter(str(tool), tmp_path)


def test_options_registration_is_persisted_without_launching_and_cancel_preserves_it(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    calls: list[object] = []
    monkeypatch.setattr("main.launch_converter", lambda *args: calls.append(args) or True)

    def accept(dialog: OptionsDialog) -> QDialog.DialogCode:
        dialog.wp_converter_path_edit.setText("../wp-conv/wp-conv.exe")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(OptionsDialog, "exec", accept)
    window.show_options_dialog()
    assert window.settings_manager.load().wp_converter_executable == "../wp-conv/wp-conv.exe"
    assert not calls

    def cancel(dialog: OptionsDialog) -> QDialog.DialogCode:
        dialog.wp_converter_path_edit.setText("changed.exe")
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(OptionsDialog, "exec", cancel)
    window.show_options_dialog()
    assert window.wp_converter_executable == "../wp-conv/wp-conv.exe"
    assert not calls
    window.launch_wp_converter()
    assert len(calls) == 1
    window.close()


def test_file_picker_cancellation_keeps_registered_path(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    dialog = OptionsDialog(window.translator, EditorSettings(wp_converter_executable="old.exe"), window)
    monkeypatch.setattr("dialogs.options_dialog.QFileDialog.getOpenFileName", lambda *args: ("", ""))
    dialog._choose_wp_converter()
    assert dialog.wp_converter_path_edit.text() == "old.exe"
    monkeypatch.setattr("dialogs.options_dialog.QFileDialog.getOpenFileName", lambda *args: ("new.exe", ""))
    dialog._choose_wp_converter()
    assert dialog.values().wp_converter_executable == "new.exe"
    window.close()


def test_launch_failure_is_reported_without_document_changes(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    source = window.editor.toPlainText()
    warnings: list[object] = []
    monkeypatch.setattr("main.QMessageBox.warning", lambda *args: warnings.append(args))
    window.launch_wp_converter()
    assert len(warnings) == 1
    assert window.editor.toPlainText() == source
    window.close()
