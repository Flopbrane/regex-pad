"""Markdown / テキスト変換のメニュー操作を確認する。"""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from editor.edit_mode import EditMode
from main import MainWindow


def test_conversion_opens_new_unsaved_tabs_without_touching_source(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave.json",
        restore_unsaved_backup=False,
    )
    original = window.editor
    source = "00分00秒 質問です。\n\n00分21秒 回答です。"
    original.setPlainText(source)
    original.document().setModified(False)

    window.transcript_to_markdown_action.trigger()
    markdown_editor = window.editor
    assert markdown_editor is not original
    assert window.tab_widget.count() == 2
    assert markdown_editor.toPlainText().startswith("## 00:00\n質問です。")
    assert markdown_editor.edit_mode_override is EditMode.MARKDOWN
    assert markdown_editor.document().isModified()
    assert original.toPlainText() == source
    assert not original.document().isModified()

    window.markdown_to_text_action.trigger()
    text_editor = window.editor
    assert text_editor.toPlainText().startswith("【00:00】\n\n質問です。")
    assert text_editor.edit_mode_override is EditMode.TEXT
    assert text_editor.document().isModified()
    assert markdown_editor.toPlainText().startswith("## 00:00")


def test_no_timestamp_leaves_current_tab_untouched(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "autosave.json",
        restore_unsaved_backup=False,
    )
    window.editor.setPlainText("時刻のない文字起こし")
    window.transcript_to_markdown_action.trigger()
    assert window.tab_widget.count() == 1
    assert window.editor.toPlainText() == "時刻のない文字起こし"
