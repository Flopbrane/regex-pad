"""Pending markers survive window moves and failed sidecar writes."""
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox

from editor.text_editor import TextEditor
from main import MainWindow


@pytest.mark.parametrize("modified", [False, True])
def test_window_move_preserves_pending_markers(tmp_path: Path, modified: bool) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "script.txt"
    path.write_text("hello world", encoding="utf-8")
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    assert window._open_file_path(path)
    original = window.editor
    original.script_markers.add(0, 5, "pink")
    if modified:
        original.moveCursor(QTextCursor.MoveOperation.End)
        original.insertPlainText("!")
    child = window.move_tab_to_new_window(window.tab_widget.currentIndex())
    assert child is not None
    markers = child.editor.script_markers
    assert [(c.selectedText(), color) for c, color in markers.ranges] == [("hello", "pink")]
    assert markers.dirty
    assert child.editor.document().isModified() == modified
    assert markers.ranges[0][0].document() is child.editor.document()
    assert child.save_file()
    restored = TextEditor()
    restored.setPlainText(path.read_text(encoding="utf-8"))
    assert restored.script_markers.load(path) is None
    assert restored.script_markers.ranges[0][0].selectedText() == "hello"


def test_failed_marker_save_blocks_close_and_can_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "script.txt"
    path.write_text("hello", encoding="utf-8")
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    assert window._open_file_path(path)
    markers = window.editor.script_markers
    markers.add(0, 5, "blue")
    original_save = markers.save

    def fail(_path: Path) -> None:
        raise PermissionError("sidecar write denied")

    monkeypatch.setattr(markers, "save", fail)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Ok)
    assert not window.save_file()
    assert markers.dirty
    assert not window.close_tab(window.tab_widget.currentIndex())
    assert window.editor.script_markers is markers
    monkeypatch.setattr(markers, "save", original_save)
    assert window.close_tab(window.tab_widget.currentIndex())
    assert markers.sidecar(path).is_file()


def test_pending_markers_block_reload_and_restore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "script.txt"
    path.write_text("hello", encoding="utf-8")
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    assert window._open_file_path(path)
    window.editor.script_markers.add(0, 5, "green")
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Ok)
    assert not window._confirm_reload_current_file()
    assert not window._confirm_discard_changes()
    window.reload_file()
    assert window.editor.script_markers.ranges[0][0].selectedText() == "hello"


def test_cancel_save_as_keeps_unsaved_marker_tab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    window.editor.setPlainText("hello")
    window.editor.script_markers.add(0, 5, "orange")
    monkeypatch.setattr(window, "_get_save_file_path", lambda: (None, "utf-8"))
    assert not window.close_tab(0)
    assert window.editor.script_markers.dirty


def test_moved_and_renamed_file_pair_restores_without_writing_on_load(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "script.txt"
    path.write_text("hello", encoding="utf-8")
    editor = TextEditor()
    editor.setPlainText("hello")
    markers = editor.script_markers
    markers.load(path)
    markers.add(0, 5, "blue")
    markers.save(path)
    folder = tmp_path / "moved"
    folder.mkdir()
    moved_path = folder / path.name
    path.rename(moved_path)
    markers.sidecar(path).rename(markers.sidecar(moved_path))
    restored = TextEditor()
    restored.setPlainText("hello")
    assert restored.script_markers.load(moved_path) is None
    assert restored.script_markers.ranges[0][0].selectedText() == "hello"
    renamed_path = folder / "renamed.txt"
    moved_path.rename(renamed_path)
    markers.sidecar(moved_path).rename(markers.sidecar(renamed_path))
    before = markers.sidecar(renamed_path).read_bytes()
    assert restored.script_markers.load(renamed_path) is None
    assert restored.script_markers.dirty
    assert restored.script_markers.ranges[0][0].selectedText() == "hello"
    assert markers.sidecar(renamed_path).read_bytes() == before


def test_second_window_cannot_overwrite_first_windows_markers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "script.txt"
    path.write_text("hello", encoding="utf-8")
    windows = [MainWindow(settings_path=tmp_path / f"settings-{i}.json", restore_unsaved_backup=False) for i in range(2)]
    for window in windows:
        assert window._open_file_path(path)
    windows[0].editor.script_markers.add(0, 5, "pink")
    assert windows[0].save_file()
    sidecar = windows[0].editor.script_markers.sidecar(path)
    before = sidecar.read_bytes()
    windows[1].editor.script_markers.add(0, 5, "green")
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Ok)
    assert not windows[1].save_file()
    assert windows[1].editor.script_markers.dirty
    assert sidecar.read_bytes() == before
