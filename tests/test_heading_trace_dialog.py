"""見出しとソース・簡易描画の同期を確認する。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from editor.edit_mode import EditMode
from main import MainWindow


def test_trace_edits_original_document_and_updates_rendering(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    source = '<h2 id="first">First</h2>\n<p>Old text</p>\n<h2 id="second">Second</h2>'
    window.editor.setPlainText(source)
    window.editor.document().setModified(False)
    window._set_edit_mode(EditMode.HTML)
    window.show_heading_trace_dialog()
    dialog = window.heading_trace_dialog
    assert dialog is not None
    assert dialog.code.document() is window.editor.document()
    first = dialog.tree.topLevelItem(0)
    assert first is not None
    dialog.tree.itemClicked.emit(first, 0)
    assert "Old text" in dialog.preview.toPlainText()
    assert "Second" not in dialog.preview.toPlainText()
    cursor = dialog.code.textCursor()
    cursor.setPosition(source.index("Old text"))
    cursor.setPosition(source.index("Old text") + len("Old text"), cursor.MoveMode.KeepAnchor)
    dialog.code.setTextCursor(cursor)
    dialog.code.insertPlainText("New text")
    assert "New text" in window.editor.toPlainText()
    assert "New text" in dialog.preview.toPlainText()
    assert window.editor.document().isModified()
    window.editor.undo()
    assert window.editor.toPlainText() == source
    assert "Old text" in dialog.preview.toPlainText()
    dialog.close()
    assert window.heading_trace_dialog is None
    assert dialog.code.document() is not window.editor.document()
    window.editor.document().setModified(False)
    window.close()


def test_trace_selects_second_heading_and_reports_anchor_mismatch(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    source = (
        '<!-- wp:heading {"anchor":"first"} --><h2 id="first">First</h2><!-- /wp:heading -->\n'
        '<p>Other text</p>\n'
        '<!-- wp:heading {"anchor":"wrong"} --><h2 id="second">Second</h2><!-- /wp:heading -->\n'
        '<p>Second body</p>\n<a href="#second">Jump</a>'
    )
    window.editor.setPlainText(source)
    window._set_edit_mode(EditMode.WORDPRESS)
    window.show_heading_trace_dialog()
    dialog = window.heading_trace_dialog
    assert dialog is not None
    second = dialog.tree.topLevelItem(1)
    assert second is not None
    dialog.tree.itemClicked.emit(second, 0)
    assert "Second body" in dialog.preview.toPlainText()
    assert "Other text" not in dialog.preview.toPlainText()
    assert 'href=#second (1)' in dialog.status.text()
    assert 'anchor=wrong' in dialog.status.text()
    cursor = dialog.code.textCursor()
    cursor.setPosition(source.index("Second body"))
    dialog.code.setTextCursor(cursor)
    dialog.code.insertPlainText("Updated ")
    assert "Updated Second body" in dialog.preview.toPlainText()
    assert "Updated Second body" in window.editor.toPlainText()
    window.editor.document().setModified(False)
    window.close()


def test_trace_closes_when_tab_changes(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.editor.setPlainText("<h2>First</h2>")
    window._set_edit_mode(EditMode.HTML)
    window.show_heading_trace_dialog()
    dialog = window.heading_trace_dialog
    assert dialog is not None
    window.create_editor_tab("<h2>Second</h2>", tmp_path / "second.html")
    assert window.heading_trace_dialog is None
    assert not dialog.isVisible()
    window.editor.document().setModified(False)
    window.close()
