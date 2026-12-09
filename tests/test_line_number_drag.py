"""行番号からの複数行選択をマウスイベントで検証する。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from editor.text_editor import TextEditor


@pytest.fixture(scope="module")
def app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def mouse(editor: TextEditor, kind: QEvent.Type, y: float, *, left: bool = True) -> None:
    button = Qt.MouseButton.LeftButton if left else Qt.MouseButton.RightButton
    moving = kind == QEvent.Type.MouseMove
    event = QMouseEvent(
        kind, QPointF(4, y), QPointF(4, y),
        Qt.MouseButton.NoButton if moving else button,
        Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(editor.line_number_area, event)


def row_y(editor: TextEditor, number: int) -> float:
    block = editor.document().findBlockByNumber(number)
    bounds = editor.blockBoundingGeometry(block).translated(editor.contentOffset())
    return bounds.top() + editor.blockBoundingRect(block).height() / 2


def make_editor(app: QApplication, source: str) -> TextEditor:
    editor = TextEditor()
    editor.resize(600, 360)
    editor.setPlainText(source)
    editor.document().setModified(False)
    editor.show()
    app.processEvents()
    return editor


@pytest.mark.parametrize("upward", [False, True])
def test_drag_selects_complete_rows_and_supports_copy_delete_undo(app: QApplication, upward: bool) -> None:
    source = "first\nsecond 😀\nthird\nfourth\nlast"
    editor = make_editor(app, source)
    first, last = (3, 1) if upward else (1, 3)
    mouse(editor, QEvent.Type.MouseButtonPress, row_y(editor, first))
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, last))
    assert editor.textCursor().selectedText() == "second 😀\u2029third\u2029fourth\u2029"
    assert editor.textCursor().position() == (
        editor.document().findBlockByNumber(1 if upward else 4).position()
    )
    mouse(editor, QEvent.Type.MouseButtonRelease, row_y(editor, last))
    assert not editor.document().isModified()
    editor.copy()
    assert QApplication.clipboard().text() == "second 😀\nthird\nfourth\n"
    editor.textCursor().removeSelectedText()
    assert editor.toPlainText() == "first\nlast"
    editor.undo()
    assert editor.toPlainText() == source
    editor.redo()
    assert editor.toPlainText() == "first\nlast"
    editor.close()


def test_drag_can_reverse_shrink_and_release_without_following_hover(app: QApplication) -> None:
    editor = make_editor(app, "one\ntwo\nthree\nfour\nfive")
    mouse(editor, QEvent.Type.MouseButtonPress, row_y(editor, 2))
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, 4))
    assert editor.textCursor().selectedText() == "three\u2029four\u2029five"
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, 2))
    assert editor.textCursor().selectedText() == "three"
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, 0))
    assert editor.textCursor().selectedText() == "one\u2029two\u2029three\u2029"
    mouse(editor, QEvent.Type.MouseButtonRelease, row_y(editor, 0))
    selection = editor.textCursor().selectedText()
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, 4))
    assert editor.textCursor().selectedText() == selection
    editor.close()


def test_wrapped_row_click_selects_whole_logical_row_and_drag_includes_empty_row(app: QApplication) -> None:
    text = "0123456789" * 6
    editor = make_editor(app, text + "\n\n終端😀")
    editor.set_fixed_column_wrap_options(enabled=True, column=8)
    app.processEvents()
    mouse(editor, QEvent.Type.MouseButtonPress, row_y(editor, 0))
    assert editor.textCursor().selectedText() == text
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, 2))
    assert editor.textCursor().selectedText() == text + "\u2029\u2029終端😀"
    assert editor.toPlainText() == text + "\n\n終端😀"
    editor.close()


@pytest.mark.parametrize("upward", [False, True])
def test_movement_outside_view_scrolls_and_extends_selection(app: QApplication, upward: bool) -> None:
    editor = make_editor(app, "\n".join(f"line {number}" for number in range(100)))
    if upward:
        editor.verticalScrollBar().setValue(40)
        app.processEvents()
    start = editor.firstVisibleBlock().blockNumber() + 2
    mouse(editor, QEvent.Type.MouseButtonPress, row_y(editor, start))
    before = editor.verticalScrollBar().value()
    mouse(editor, QEvent.Type.MouseMove, -20 if upward else editor.viewport().height() + 20)
    after = editor.verticalScrollBar().value()
    assert after < before if upward else after > before
    assert editor.textCursor().hasSelection()
    assert not editor.document().isModified()
    editor.close()


def test_right_button_and_document_edits_do_not_continue_old_drag(app: QApplication) -> None:
    editor = make_editor(app, "one\ntwo\nthree")
    mouse(editor, QEvent.Type.MouseButtonPress, row_y(editor, 0))
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, 2), left=False)
    assert editor.textCursor().selectedText() == "one"
    mouse(editor, QEvent.Type.MouseButtonPress, row_y(editor, 0))
    editor.setPlainText("new\ntext\nonly")
    mouse(editor, QEvent.Type.MouseMove, row_y(editor, 2))
    assert not editor.textCursor().hasSelection()
    editor.close()
