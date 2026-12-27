"""メインウインドウのタブを検証する。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QFileDialog, QMessageBox

import main as main_module
from editor.edit_mode import EditMode
from fileio.unsaved_backup_manager import (
    UnsavedBackup,
    UnsavedBackupManager,
    UnsavedBackupSession,
)
from main import MainWindow
from settings.settings_manager import SettingsManager


@pytest.fixture(scope="session")
def app() -> QApplication:
    """GUIテストで共用するQApplicationを用意する。"""
    application = QApplication.instance()
    if application is None:
        application = QApplication(sys.argv)
    assert isinstance(application, QApplication)
    return application


@pytest.mark.parametrize("with_files", [False, True])
def test_main_opens_startup_arguments_in_a_new_process(tmp_path: Path, with_files: bool) -> None:
    project = Path(__file__).resolve().parents[1]
    folder = tmp_path / "日本語 フォルダー"
    folder.mkdir()
    markdown = folder / "作業 メモ.md"
    markdown.write_text("# 起動時に開く", encoding="utf-8")
    text = tmp_path / "second.txt"
    text.write_text("second document", encoding="utf-8")
    probe = """
import json
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import main
from app_logging import AppLogger

main.LOGGER = AppLogger(Path("logs").absolute())

class StartupProbe(main.MainWindow):
    def __init__(self):
        super().__init__(settings_path=Path("test-settings.json"), restore_unsaved_backup=False)
        QTimer.singleShot(0, self.report)

    def report(self):
        editors = [self._editor_at(index) for index in range(self.tab_widget.count())]
        print(json.dumps([
            [str(self.tab_file_paths[editor]) if self.tab_file_paths[editor] else None,
             editor.toPlainText(), self._edit_mode_for(editor).value, editor.document().isModified()]
            for editor in editors
        ]))
        QApplication.exit()

main.MainWindow = StartupProbe
raise SystemExit(main.main())
"""
    arguments = [str(markdown.relative_to(tmp_path)), str(text), str(markdown)] if with_files else []
    result = subprocess.run(
        [sys.executable, "-c", probe, "-platform", "offscreen", *arguments],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(project), "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == (
        [[str(markdown), "# 起動時に開く", "markdown", False],
         [str(text), "second document", "text", False]]
        if with_files else [[None, "", "wordpress", False]]
    )


@pytest.mark.parametrize("failure", ["missing", "invalid_encoding", "directory"])
def test_startup_reports_file_errors_and_opens_later_files(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    unreadable = tmp_path / "読めない ファイル.md"
    if failure == "invalid_encoding":
        unreadable.write_bytes(b"\xff")
    elif failure == "directory":
        unreadable.mkdir()
    good = tmp_path / "本文.md"
    good.write_text("# 本文", encoding="utf-8")
    errors: list[str] = []
    monkeypatch.setattr(QMessageBox, "critical", lambda _parent, _title, message: errors.append(message))
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, message: errors.append(message))

    window.open_startup_files([str(unreadable)])
    assert window.tab_widget.count() == 1
    assert window.current_save_file_path is None
    assert len(errors) == 1 and str(unreadable) in errors[0]

    errors.clear()
    window.open_startup_files([str(unreadable), str(good)])
    assert len(errors) == 1 and str(unreadable) in errors[0]
    assert window.tab_widget.count() == 1
    assert window.current_save_file_path == good
    assert window.editor.toPlainText() == "# 本文"


def test_startup_uses_restored_tab_for_same_file(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved = tmp_path / "復元された メモ.md"
    saved.write_text("disk copy", encoding="utf-8")
    backup = tmp_path / "backup.json"
    assert UnsavedBackupManager(backup).save_session(
        UnsavedBackupSession(tabs=[UnsavedBackup("recovered edits", "utf-8", saved)])
    )
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    window = MainWindow(settings_path=tmp_path / "settings.json", unsaved_backup_path=backup)
    restored = window.editor
    other = tmp_path / "その他.md"
    other.write_text("other document", encoding="utf-8")

    window.open_startup_files([str(other), str(saved)])

    assert window.tab_widget.count() == 2
    assert window.editor is restored
    assert window.editor.toPlainText() == "recovered edits"
    assert window.editor.document().isModified()
    assert window._active_edit_mode() is EditMode.MARKDOWN


def test_open_menu_loads_file_with_the_selected_encoding(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    load_file_path = tmp_path / "開く メモ.md"
    load_file_path.write_text("# メモ", encoding="cp932")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(load_file_path), ""))

    window.open_file("cp932")

    assert window.tab_widget.count() == 2
    assert window.current_save_file_path == load_file_path
    assert window.current_encoding == "cp932"
    assert window.editor.toPlainText() == "# メモ"
    assert window._active_edit_mode() is EditMode.MARKDOWN


def test_new_file_adds_tab_without_clearing_current_text(
    app: QApplication,
    tmp_path: Path,
) -> None:
    """消去時の現在の文字列を省いた場合、新規のファイルがタブを追加することを確認する。"""
    _ = app
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave" / "unsaved_backup.json",
    )
    window.editor.setPlainText("first document")

    window.new_file()

    assert window.tab_widget.count() == 2
    first_editor = window._editor_at(0)
    assert first_editor is not None
    assert first_editor.toPlainText() == "first document"
    assert window.editor.toPlainText() == ""


@pytest.mark.parametrize(
    ("file_type", "file_name", "saved_name"),
    [
        ("*.md", "draft", "draft.md"),
        ("*.css", "draft", "draft.css"),
        ("*.wp.html", "draft", "draft.wp.html"),
        ("*.js", "draft.custom", "draft.custom"),
        ("*", "draft", "draft"),
    ],
)
def test_save_dialog_uses_the_selected_extension(
    app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    file_type: str,
    file_name: str,
    saved_name: str,
) -> None:
    """保存ダイアログでの形式変更と、明示した拡張子を検証する。"""
    _ = app
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)

    def select_file_type(dialog: QFileDialog) -> int:
        """ファイルの種類をキー操作で選び、名前を指定して保存する。"""
        type_combo = dialog.findChild(QComboBox, "fileTypeCombo")
        assert type_combo is not None
        assert dialog.defaultSuffix() == "md"
        while not type_combo.currentText().endswith(f"({file_type})"):
            old_index = type_combo.currentIndex()
            QTest.keyClick(type_combo, Qt.Key.Key_Down)
            assert type_combo.currentIndex() != old_index
        dialog.setDirectory(str(tmp_path))
        dialog.selectFile(file_name)
        dialog.accept()
        assert dialog.result() == QFileDialog.DialogCode.Accepted
        return dialog.result()

    monkeypatch.setattr(QFileDialog, "exec", select_file_type)
    selected_path, _ = window._get_save_file_path()
    assert selected_path == tmp_path / saved_name


def test_main_window_uses_config_json_by_default(
    app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """メインウインドウが既定の設定ファイルとしてconfig.jsonを使うことを確認する。"""
    _ = app
    config_path = tmp_path / "config.json"
    monkeypatch.setattr(main_module, "default_config_path", lambda: config_path)

    window = MainWindow(restore_unsaved_backup=False)

    assert window.settings_manager.settings_path == config_path


def test_main_window_applies_config_colors_and_font_on_startup(
    app: QApplication,
    tmp_path: Path,
) -> None:
    """メインウインドウが構成設定の色とフォントでの起動時のを適用することを確認する。"""
    _ = app
    settings_path = tmp_path / "config.json"
    SettingsManager(settings_path).save(
        word_wrap_enabled=False,
        line_numbers_enabled=True,
        ruler_enabled=False,
        visible_spaces_enabled=False,
        visible_tabs_enabled=False,
        visible_newlines_enabled=False,
        fixed_column_wrap_enabled=False,
        fixed_column_wrap_column=80,
        startup_restore_enabled=True,
        language_code="ja",
        default_encoding="utf-8",
        newline_code="lf",
        window_width=900,
        window_height=650,
        font_family="Meiryo",
        font_size=14,
        editor_background_color="#101820",
        editor_text_color="#f5f7fa",
        html_tag_color="#33ccff",
        wordpress_core_block_color="#99aabb",
    )

    window = MainWindow(settings_path=settings_path, restore_unsaved_backup=False)

    assert window.font_family == "Meiryo"
    assert window.font_size == 14
    assert window.editor.font().family() == "Meiryo"
    assert window.editor.font().pointSize() == 14
    assert window.editor.editor_background_color == "#101820"
    assert window.editor.editor_text_color == "#f5f7fa"
    assert window.editor.html_tag_color == "#33ccff"
    assert window.editor.wordpress_core_block_color == "#99aabb"


def test_unsaved_tab_title_uses_first_line(app: QApplication, tmp_path: Path) -> None:
    """未保存のタブのタイトルが先頭行を使うことを確認する。"""
    _ = app
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave" / "unsaved_backup.json",
    )

    window.editor.setPlainText("draft title\nbody")
    window.editor.document().setModified(True)
    window._update_tab_titles()

    assert window.tab_widget.tabText(0) == "*draft title"


def test_duplicate_tab_copies_text_as_unsaved_tab(
    app: QApplication,
    tmp_path: Path,
) -> None:
    """タブを複製すると、同じ本文を持つ未保存のタブが開くことを確認する。"""
    _ = app
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave" / "unsaved_backup.json",
    )
    window.editor.setPlainText("backup draft\nbody")

    duplicate_editor = window.duplicate_tab(0)

    assert duplicate_editor is not None
    assert window.tab_widget.count() == 2
    assert duplicate_editor.toPlainText() == "backup draft\nbody"
    assert duplicate_editor.document().isModified()
    assert window.tab_widget.tabText(1) == "*backup draft"


def test_tab_width_setting_is_applied_to_new_tabs(
    app: QApplication,
    tmp_path: Path,
) -> None:
    """タブ幅の設定が新規のタブが適用されることを確認する。"""
    _ = app
    settings_path = tmp_path / "settings.json"
    SettingsManager(settings_path).save(
        word_wrap_enabled=False,
        line_numbers_enabled=True,
        ruler_enabled=False,
        visible_spaces_enabled=False,
        visible_tabs_enabled=False,
        visible_newlines_enabled=False,
        fixed_column_wrap_enabled=False,
        fixed_column_wrap_column=80,
        startup_restore_enabled=True,
        language_code="ja",
        default_encoding="utf-8",
        newline_code="lf",
        window_width=900,
        window_height=650,
        tab_width=8,
    )
    window = MainWindow(settings_path=settings_path)

    expected_width = window.editor.fontMetrics().horizontalAdvance(" ") * 8
    assert window.editor.tabStopDistance() == expected_width

    window.new_file()

    assert window.editor.tabStopDistance() == expected_width


def test_close_tab_autosaves_unsaved_changes_without_prompt(
    app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """閉じる操作のタブのを自動保存するの未保存の変更（確認画面なし）を確認する。"""
    _ = app
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave" / "unsaved_backup.json",
    )
    window.editor.setPlainText("discard me")
    window.editor.document().setModified(True)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: pytest.fail("unsaved prompt should not open"),
    )

    closed = window.close_tab(0)

    assert closed
    assert window.tab_widget.count() == 1
    assert window.editor.toPlainText() == ""


def test_close_tab_stops_when_autosave_fails(
    app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """自動保存が失敗するの場合、閉じる操作のタブが停止することを確認する。"""
    _ = app
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave" / "unsaved_backup.json",
    )
    window.editor.setPlainText("keep me")
    window.editor.document().setModified(True)
    monkeypatch.setattr(
        window.unsaved_backup_manager,
        "save_session",
        lambda session: False,
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: pytest.fail("unsaved prompt should not open"),
    )
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda *args, **kwargs: QMessageBox.StandardButton.Ok,
    )

    closed = window.close_tab(0)

    assert not closed
    assert window.tab_widget.count() == 1
    assert window.editor.toPlainText() == "keep me"


def test_move_tab_to_new_window_moves_text_and_removes_source_tab(
    app: QApplication,
    tmp_path: Path,
) -> None:
    """移動のタブのへの新規のウインドウが文字列を移動するとともに、元のタブを取り除くことを確認する。"""
    _ = app
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.editor.setPlainText("compare this\nbody")

    new_window = window.move_tab_to_new_window(0)

    assert new_window is not None
    assert new_window.editor.toPlainText() == "compare this\nbody"
    assert window.editor.toPlainText() == ""
    assert len(window.tab_windows) == 1


def test_move_tab_to_new_window_stops_when_autosave_fails(
    app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """自動保存が失敗するの場合、移動のタブのへの新規のウインドウが停止することを確認する。"""
    _ = app
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave" / "unsaved_backup.json",
    )
    window.editor.setPlainText("keep in source")
    window.editor.document().setModified(True)
    monkeypatch.setattr(
        window.unsaved_backup_manager,
        "save_session",
        lambda session: False,
    )
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda *args, **kwargs: QMessageBox.StandardButton.Ok,
    )

    new_window = window.move_tab_to_new_window(0)

    assert new_window is None
    assert window.tab_widget.count() == 1
    assert window.editor.toPlainText() == "keep in source"
    assert window.tab_windows == []


def test_each_window_has_uuid_and_child_window_is_registered(
    app: QApplication,
    tmp_path: Path,
) -> None:
    """各ウインドウがUUIDと子要素のウインドウの登録済みのを持つことを確認する。"""
    _ = app
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.editor.setPlainText("child window source")

    new_window = window.move_tab_to_new_window(0)

    assert new_window is not None
    assert uuid.UUID(window.window_id)
    assert uuid.UUID(new_window.window_id)
    assert new_window.window_id != window.window_id
    assert window.child_windows[new_window.window_id] is new_window
