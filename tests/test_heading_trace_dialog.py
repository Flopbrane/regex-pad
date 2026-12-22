"""見出しとソース・簡易描画の同期を確認する。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication

from editor.edit_mode import EditMode
from editor.trace_preview import element_at_line, marked_html
from main import MainWindow


def test_trace_markers_follow_visible_tags_but_skip_comment_examples() -> None:
    source = '<!-- <p>example</p> -->\n<p>絵文字😀<strong>強調</strong></p>'
    marked, positions = marked_html(source)
    assert len(positions) == 2
    assert positions[0] == source.index("<p>絵文字")
    assert positions[1] == source.index("<strong>")
    assert element_at_line(positions, source.index("強調")) == positions[1]
    assert marked.count('name="trace-source-') == 2
    link_html, link_positions = marked_html('<p><a href="#next"><strong>jump</strong></a></p>')
    assert len(link_positions) == 2
    assert '<a href="#next"><strong>jump</strong></a>' in link_html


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
    assert "Second" in dialog.preview.toPlainText()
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
    assert "Other text" in dialog.preview.toPlainText()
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


def test_trace_scrolls_full_preview_with_source_tags(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    source = "\n".join(f"<p>Paragraph {index:03}</p>" for index in range(160))
    window.editor.setPlainText(source)
    window._set_edit_mode(EditMode.HTML)
    window.show_heading_trace_dialog()
    dialog = window.heading_trace_dialog
    assert dialog is not None
    app.processEvents()
    dialog.code.verticalScrollBar().setValue(75)
    app.processEvents()
    first_line = dialog.code.firstVisibleBlock().blockNumber()
    assert first_line >= 70
    preview_top = dialog.preview.cursorForPosition(QPoint(5, 5)).block().text()
    assert f"Paragraph {first_line:03}" in preview_top
    window.editor.document().setModified(False)
    window.close()


def test_trace_does_not_jump_to_top_for_empty_wordpress_separator(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    paragraphs = "\n".join(f"<p>Paragraph {index:03}</p>" for index in range(100))
    source = (
        paragraphs + "\n<!-- wp:html -->\n"
        '<div\n style="--separator-thickness: 4px; height: var(--separator-thickness);"\n'
        ' aria-hidden="true"\n></div>\n<!-- /wp:html -->\n'
        '<h2>Following heading</h2>\n'
        + "\n".join(f"<p>After {index:03}</p>" for index in range(20))
    )
    window.editor.setPlainText(source)
    window._set_edit_mode(EditMode.WORDPRESS)
    window.show_heading_trace_dialog()
    dialog = window.heading_trace_dialog
    assert dialog is not None
    app.processEvents()
    dialog.code.verticalScrollBar().setValue(99)
    app.processEvents()
    assert dialog.preview.verticalScrollBar().value() > 0
    dialog.code.verticalScrollBar().setValue(104)
    app.processEvents()
    assert dialog.code.firstVisibleBlock().blockNumber() >= 100
    assert dialog.preview.verticalScrollBar().value() > 0
    preview_top = dialog.preview.cursorForPosition(QPoint(5, 5)).block().text()
    assert "Paragraph 000" not in preview_top
    window.editor.document().setModified(False)
    window.close()


def test_trace_no_scroll_does_not_cache_and_resize_clears_cache(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    window.editor.setPlainText("\n".join(f"<p>Paragraph {i}</p>" for i in range(100)))
    window._set_edit_mode(EditMode.HTML)
    window.show_heading_trace_dialog()
    dialog = window.heading_trace_dialog
    assert dialog is not None
    app.processEvents()
    dialog.code.verticalScrollBar().setValue(50)
    app.processEvents()
    dialog._unavailable_positions.clear()
    dialog.preview.verticalScrollBar().setMaximum(0)
    dialog._sync_preview_scroll()
    assert not dialog._unavailable_positions
    dialog._unavailable_positions.add(123)
    dialog.preview.resize(dialog.preview.width() - 80, dialog.preview.height())
    app.processEvents()
    assert not dialog._unavailable_positions
    window.editor.document().setModified(False)
    window.close()


def test_trace_code_reuses_swatches_and_main_editor_actions(tmp_path: Path, monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.editor.setPlainText('<h2>Title</h2>\n<p style="color: #AABBCC">Body</p>')
    window._set_edit_mode(EditMode.HTML)
    window.show_heading_trace_dialog()
    dialog = window.heading_trace_dialog
    assert dialog is not None
    assert dialog.code.html_highlighter is window.editor.html_highlighter
    assert dialog.code.html_highlighter.inline_color_enabled
    app.processEvents()
    assert any(color == "#AABBCC" for _, _, color in dialog.code._visible_inline_colors(QRect(0, 0, 2000, 2000)))

    class MenuStub:
        def exec(self, _point: QPoint) -> None:
            window.insert_text_at_cursor("<em>inserted</em>")

    monkeypatch.setattr(window, "_create_editor_context_menu", MenuStub)
    offset = window.editor.toPlainText().index("Body")
    cursor = dialog.code.textCursor()
    cursor.setPosition(offset)
    dialog.code.setTextCursor(cursor)
    point = dialog.code.cursorRect(cursor).center()
    dialog._show_code_context_menu(point)
    assert "<em>inserted</em>Body" in window.editor.toPlainText()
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
