"""実際のQt文書レイアウトで折り返し境界とルーラーを検証する。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QFont, QFontDatabase, QTextCursor
from PySide6.QtWidgets import QApplication

from editor.editor_tab import EditorTab
from editor.text_editor import TextEditor


@pytest.fixture(scope="module")
def app() -> QApplication:
    application = QApplication.instance() or QApplication([])
    assert isinstance(application, QApplication)
    # The offscreen platform does not discover Windows system fonts here.
    for filename in ("arial.ttf", "consola.ttf", "YuGothR.ttc"):
        font_path = Path("C:/Windows/Fonts") / filename
        if not font_path.exists():
            pytest.skip("Windows reference fonts are unavailable")
        assert QFontDatabase.addApplicationFont(str(font_path)) >= 0
    return application


@pytest.mark.parametrize("family", ["Arial", "Consolas", "Yu Gothic UI"])
@pytest.mark.parametrize("size", [10, 13, 16, 20])
@pytest.mark.parametrize("column", [8, 10, 20, 40, 80])
def test_reference_digits_wrap_at_requested_width(app: QApplication, family: str, size: int, column: int) -> None:
    editor = TextEditor()
    editor.resize(3000, 500)
    editor.setFont(QFont(family, size))
    source = "0" * (column * 3)
    editor.setPlainText(source)
    editor.document().setModified(False)
    editor.set_fixed_column_wrap_options(enabled=True, column=column)
    editor.show()
    app.processEvents()
    layout = editor.document().firstBlock().layout()
    assert layout is not None
    assert layout.lineAt(0).textLength() == column
    assert abs(layout.lineAt(0).width() - editor.fixed_column_wrap_pixel_width()) < 1.1
    guide = editor.fixed_column_wrap_line_x()
    assert guide is not None
    assert abs(guide - (editor.text_origin_x() + layout.lineAt(0).width())) < 1.1
    assert editor.toPlainText() == source
    assert not editor.document().isModified()
    editor.close()


def test_labels_keep_size_and_positions_follow_font_gutter_and_scroll(app: QApplication) -> None:
    editor = TextEditor()
    tab = EditorTab(editor)
    tab.resize(900, 500)
    tab.show()
    label_heights = []
    for size in (10, 13, 16, 20):
        editor.setFont(QFont("Arial", size))
        editor.set_fixed_column_wrap_options(enabled=True, column=8)
        editor.setPlainText("0" * 80 + "\n" * 100)
        app.processEvents()
        assert tab.ruler.font().pointSizeF() == 9.0
        label_heights.append(tab.ruler.height())
        guide = editor.fixed_column_wrap_line_x()
        assert guide is not None
        mapped = tab.ruler.mapFromGlobal(editor.viewport().mapToGlobal(QPoint(guide, 0))).x()
        assert tab.ruler.column_at_x(mapped) == 8
        assert editor.document().firstBlock().layout().lineAt(0).textLength() == 8
    assert len(set(label_heights)) == 1
    editor.set_fixed_column_wrap_options(enabled=False, column=8)
    editor.setPlainText("0" * 500)
    editor.horizontalScrollBar().setValue(100)
    editor.set_line_numbers_enabled(False)
    app.processEvents()
    x = round(tab.ruler.text_origin_x() + 20 * editor.reference_character_width())
    assert tab.ruler.column_at_x(x) == 20
    tab.close()


def test_wrapping_changes_reflow_without_modifying_undo_or_other_tab(app: QApplication) -> None:
    editor = TextEditor()
    editor.setPlainText("0" * 100)
    editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.insertPlainText("end")
    editor.set_fixed_column_wrap_options(enabled=True, column=8)
    editor.setFont(QFont("Arial", 20))
    editor.set_line_numbers_enabled(False)
    app.processEvents()
    editor.undo()
    assert editor.toPlainText() == "0" * 100
    editor.redo()
    assert editor.toPlainText() == "0" * 100 + "end"


def test_proportional_glyphs_use_visual_width_instead_of_literal_count(app: QApplication) -> None:
    editor = TextEditor()
    editor.resize(900, 400)
    editor.setFont(QFont("Arial", 16))
    editor.set_fixed_column_wrap_options(enabled=True, column=8)
    editor.show()
    counts = []
    for text in ("W" * 80, "i" * 80):
        editor.setPlainText(text)
        app.processEvents()
        counts.append(editor.document().firstBlock().layout().lineAt(0).textLength())
    assert counts[0] < counts[1]
    editor.close()
