"""Persistent markers retain document content and stay independent per file."""
import json
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMenu

from editor.text_editor import TextEditor


def test_marker_save_reopen_edit_delete_and_isolation(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    a, b = tmp_path / 'a.md', tmp_path / 'b.txt'
    a.write_text('😀hello\nsecond', encoding='utf-8')
    b.write_text('other text', encoding='utf-8')
    editor = TextEditor()
    editor.setPlainText(a.read_text(encoding='utf-8'))
    markers = editor.script_markers
    assert markers.load(a) is None
    markers.add(2, 7, 'yellow')
    markers.add(8, 14, 'blue')
    markers.save(a)
    assert markers.sidecar(a).exists()
    other = TextEditor()
    other.setPlainText(b.read_text(encoding='utf-8'))
    assert other.script_markers.load(b) is None
    assert not other.script_markers.ranges
    restored = TextEditor()
    restored.setPlainText(a.read_text(encoding='utf-8'))
    assert restored.script_markers.load(a) is None
    assert [c.selectedText() for c, _ in restored.script_markers.ranges] == ['hello', 'second']
    cursor = QTextCursor(restored.document())
    cursor.setPosition(0)
    cursor.insertText('x')
    assert restored.script_markers.ranges[0][0].selectedText() == 'hello'
    a.write_text(restored.toPlainText(), encoding='utf-8')
    restored.script_markers.save(a)
    assert restored.script_markers.remove_at(4)
    assert restored.script_markers.remove_at(11)
    restored.script_markers.save(a)
    assert not markers.sidecar(a).exists()


def test_changed_external_file_is_not_overwritten(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / 'a.txt'
    path.write_text('abcdef', encoding='utf-8')
    editor = TextEditor()
    editor.setPlainText('abcdef')
    editor.script_markers.load(path)
    editor.script_markers.add(0, 3, 'pink')
    editor.script_markers.save(path)
    sidecar = editor.script_markers.sidecar(path)
    original = sidecar.read_text(encoding='utf-8')
    other = TextEditor()
    other.setPlainText('new content')
    assert other.script_markers.load(path) is not None
    assert not other.script_markers.ranges
    assert sidecar.read_text(encoding='utf-8') == original


def test_undo_restores_deleted_marked_text() -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    editor = TextEditor()
    editor.setPlainText("hello world")
    editor.script_markers.add(0, 5, "yellow")
    cursor = QTextCursor(editor.document())
    cursor.setPosition(0)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    cursor.removeSelectedText()
    editor.undo()
    assert editor.script_markers.ranges[0][0].selectedText() == "hello"
    editor.redo()
    assert not editor.script_markers.ranges[0][0].hasSelection()


def test_window_menu_saves_and_restores_marker(tmp_path: Path) -> None:
    from main import MainWindow

    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / 'script.md'
    path.write_text('sample dialogue', encoding='utf-8')
    window = MainWindow(settings_path=tmp_path / 'settings.json', restore_unsaved_backup=False)
    assert window._open_file_path(path)
    editor = window.editor
    cursor = editor.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(6, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)
    menu = window._create_editor_context_menu(2)
    marker_menu = next(action.menu() for action in menu.actions() if action.menu() and action.text() == window.translator.text('script_marker.menu'))
    assert isinstance(marker_menu, QMenu)
    marker_menu.actions()[0].trigger()
    assert editor.script_markers.sidecar(path).exists()
    remove_menu = window._create_editor_context_menu(2)
    remove = next(action for action in remove_menu.actions() if action.text() == window.translator.text('script_marker.remove'))
    assert remove.isEnabled()
    remove.trigger()
    assert not editor.script_markers.sidecar(path).exists()
    editor.document().setModified(False)
    window.close()


def test_adjacent_sidecar_and_no_marker_files(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    editor = TextEditor()
    editor.setPlainText("example")
    md, txt = tmp_path / "script.md", tmp_path / "script.txt"
    md.write_text("example", encoding="utf-8")
    editor.script_markers.load(md)
    editor.script_markers.save(md)
    assert not (tmp_path / "script.md.marker.json").exists()
    editor.script_markers.add(0, 7, "yellow")
    editor.script_markers.save(md)
    assert (tmp_path / "script.md.marker.json").is_file()
    assert not (tmp_path / "marker").exists()
    editor.script_markers.save(txt)
    assert (tmp_path / "script.txt.marker.json").is_file()
    assert (tmp_path / "script.md.marker.json").is_file()


def test_new_or_changed_sidecar_is_never_overwritten_or_deleted(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "script.txt"
    path.write_text("hello", encoding="utf-8")
    editor = TextEditor()
    editor.setPlainText("hello")
    editor.script_markers.load(path)
    editor.script_markers.add(0, 5, "yellow")
    sidecar = editor.script_markers.sidecar(path)
    sidecar.write_text("unrelated", encoding="utf-8")
    with pytest.raises(FileExistsError):
        editor.script_markers.save(path)
    assert sidecar.read_text(encoding="utf-8") == "unrelated"
    sidecar.unlink()
    editor.script_markers.save(path)
    sidecar.write_text("changed by another editor", encoding="utf-8")
    editor.script_markers.remove_at(1)
    with pytest.raises(FileExistsError):
        editor.script_markers.save(path)
    assert sidecar.read_text(encoding="utf-8") == "changed by another editor"


def test_saved_marker_contains_selected_text_and_loads_old_format(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "script.md"
    text = "前😀文\n二行目\n終"
    path.write_text(text, encoding="utf-8")
    editor = TextEditor()
    editor.setPlainText(text)
    assert editor.script_markers.load(path) is None
    # UTF-16 positions: the emoji occupies two code units.
    editor.script_markers.add(1, 8, "yellow")
    editor.script_markers.save(path)
    sidecar = editor.script_markers.sidecar(path)
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert data["markers"][0]["text"] == "😀文\n二行目"
    del data["markers"][0]["text"]
    sidecar.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    restored = TextEditor()
    restored.setPlainText(text)
    assert restored.script_markers.load(path) is None
    assert restored.script_markers.ranges[0][0].selection().toPlainText() == "😀文\n二行目"
    restored.script_markers.save(path)
    assert json.loads(sidecar.read_text(encoding="utf-8"))["markers"][0]["text"] == "😀文\n二行目"
