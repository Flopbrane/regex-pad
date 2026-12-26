"""Durable marker checkpoints survive process death without overwriting sources."""
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox

from editor.text_editor import TextEditor
from fileio.unsaved_backup_manager import (
    UnsavedBackupManager,
)
from main import MainWindow


def window_with_backups(tmp_path: Path) -> MainWindow:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    return MainWindow(settings_path=tmp_path / "settings.json", unsaved_backup_path=tmp_path / "autosave" / "session.json",
                      restore_unsaved_backup=False)


@pytest.mark.parametrize("remove", [False, True])
def test_marker_only_checkpoint_restores_without_disk_writes(tmp_path: Path, remove: bool) -> None:
    window = window_with_backups(tmp_path)
    path = tmp_path / "script.txt"
    path.write_text("hello", encoding="utf-8")
    assert window._open_file_path(path)
    window._set_script_marker(window.editor, 0, 5, "pink")
    sidecar = window.editor.script_markers.sidecar(path)
    before = sidecar.read_bytes()
    if remove:
        window.editor.script_markers.remove_at(1)
    else:
        window.editor.script_markers.add(0, 5, "green")
    # A pending marker-only write must enter recovery even with a clean source.
    assert not window.editor.document().isModified()
    assert window._save_unsaved_backup()
    session = window.unsaved_backup_manager.load_session()
    assert session is not None
    other = window_with_backups(tmp_path / "other")
    other._restore_unsaved_backup_session(session)
    assert not other.editor.document().isModified()
    assert other.editor.script_markers.dirty
    assert [color for _, color in other.editor.script_markers.ranges] == ([] if remove else ["green"])
    assert sidecar.read_bytes() == before
    assert path.read_text(encoding="utf-8") == "hello"
    assert other.save_file()
    assert sidecar.exists() != remove


@pytest.mark.parametrize("conflict", ["source", "sidecar"])
def test_recovered_save_refuses_external_changes_before_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conflict: str) -> None:
    window = window_with_backups(tmp_path)
    path = tmp_path / "script.txt"
    path.write_text("hello", encoding="utf-8")
    assert window._open_file_path(path)
    window._set_script_marker(window.editor, 0, 5, "pink")
    window.editor.moveCursor(QTextCursor.MoveOperation.End)
    window.editor.insertPlainText("!")
    session = window.unsaved_backup_manager.load_session()
    assert session is not None
    sidecar = window.editor.script_markers.sidecar(path)
    (path if conflict == "source" else sidecar).write_text("external change", encoding="utf-8")
    source_before, json_before = path.read_bytes(), sidecar.read_bytes()
    other = window_with_backups(tmp_path / "other")
    other._restore_unsaved_backup_session(session)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Ok)
    assert not other.save_file()
    assert path.read_bytes() == source_before
    assert sidecar.read_bytes() == json_before
    assert other.editor.toPlainText() == "hello!"
    assert other.editor.script_markers.ranges
    destination = tmp_path / "recovered-copy.txt"
    assert other._save_to_path(destination)
    assert destination.read_text(encoding="utf-8") == "hello!"


@pytest.mark.parametrize("invalid", ["hash", "offset", "color", "surrogate", "path", "base64"])
def test_invalid_marker_state_keeps_text_and_payload_for_repair(tmp_path: Path, invalid: str) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    editor = TextEditor()
    editor.setPlainText("a😀b")
    editor.script_markers.add(1, 3, "pink")
    state = copy.deepcopy(editor.script_markers.recovery_state())
    if invalid == "hash":
        state["text_sha256"] = "bad"
    elif invalid == "offset":
        state["ranges"] = [[0, 999, "pink"]]
    elif invalid == "color":
        state["ranges"] = [[0, 1, "unknown"]]
    elif invalid == "surrogate":
        state["ranges"] = [[1, 2, "pink"]]
    elif invalid == "path":
        state["sidecar_path"] = str(tmp_path / "unrelated.json")
    else:
        state["sidecar_data"] = "!bad!"
    other = TextEditor()
    other.setPlainText(editor.toPlainText())
    assert other.script_markers.restore_recovery(state, None) is not None
    assert other.toPlainText() == editor.toPlainText()
    assert not other.script_markers.ranges
    assert other.script_markers.blocked
    assert other.script_markers.recovery_state() == state


def test_two_windows_keep_independent_journals_and_live_windows_are_skipped(tmp_path: Path) -> None:
    first = window_with_backups(tmp_path)
    second = window_with_backups(tmp_path)
    for window, text, color in ((first, "first", "green"), (second, "second", "pink")):
        window.editor.setPlainText(text)
        window._set_script_marker(window.editor, 0, len(text), color)
    first_path = first.unsaved_backup_manager.journal_path
    second_path = second.unsaved_backup_manager.journal_path
    assert first_path is not None and second_path is not None and first_path != second_path
    first_session = first.unsaved_backup_manager.load_session_from_path(first_path)
    second_session = second.unsaved_backup_manager.load_session_from_path(second_path)
    assert first_session is not None and first_session.tabs[0].text == "first"
    assert second_session is not None and second_session.tabs[0].text == "second"
    inspector = UnsavedBackupManager(first.unsaved_backup_manager.backup_path)
    assert inspector.load_recovery_session() is None
    first.editor.document().setModified(False)
    first.editor.script_markers.dirty = False
    assert first._save_unsaved_backup()
    assert second_path.exists()
    remaining = second.unsaved_backup_manager.load_session()
    assert remaining is not None and remaining.tabs[0].text == "second"


@pytest.mark.parametrize("window_count", [1, 2])
def test_actual_abrupt_exit_recovers_pending_unicode_markers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, window_count: int) -> None:
    backup = tmp_path / "autosave" / "session.json"
    script = """
import os, sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from main import MainWindow
app = QApplication([])
root = Path(sys.argv[1])
window = MainWindow(settings_path=root / 'settings.json', unsaved_backup_path=root / 'autosave' / 'session.json', restore_unsaved_backup=False)
window.editor.setPlainText('前😀台詞\\n次')
window._set_script_marker(window.editor, 1, 5, 'blue')
if sys.argv[2] == '2':
    second = MainWindow(settings_path=root / 'settings.json', unsaved_backup_path=root / 'autosave' / 'session.json', restore_unsaved_backup=False)
    second.editor.setPlainText('second')
    second._set_script_marker(second.editor, 0, 6, 'pink')
os._exit(37)
"""
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path), str(window_count)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                            capture_output=True, timeout=30, check=False)
    assert result.returncode == 37, result.stderr.decode(errors="replace")
    before = backup.read_bytes()
    app = QApplication.instance() or QApplication([])
    assert app is not None
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    restored = MainWindow(settings_path=tmp_path / "settings.json", unsaved_backup_path=backup)
    assert restored.tab_widget.count() == window_count
    unicode_index = next(i for i in range(window_count)
                         if (editor := restored._editor_at(i)) is not None and editor.toPlainText().startswith("前"))
    restored.tab_widget.setCurrentIndex(unicode_index)
    assert restored.editor.toPlainText() == "前😀台詞\n次"
    assert [(c.selectedText(), color) for c, color in restored.editor.script_markers.ranges] == [("😀台詞", "blue")]
    assert restored.editor.script_markers.dirty
    archives = list((backup.parent / "sessions" / "recovered").glob("*.json"))
    assert len(archives) == window_count
    assert any(json.loads(path.read_text(encoding="utf-8"))["tabs"] == json.loads(before)["tabs"] for path in archives)


def test_failed_checkpoint_keeps_previous_recovery_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    window = window_with_backups(tmp_path)
    window.editor.setPlainText("hello")
    window._set_script_marker(window.editor, 0, 5, "pink")
    journal = window.unsaved_backup_manager.journal_path
    assert journal is not None
    before = journal.read_bytes()
    original_replace = Path.replace

    def fail_replace(path: Path, target: Path) -> Path:
        if target == journal:
            raise PermissionError("checkpoint denied")
        return original_replace(path, target)

    monkeypatch.setattr(Path, "replace", fail_replace)
    window.editor.script_markers.add(0, 5, "blue")
    assert not window._save_unsaved_backup()
    assert journal.read_bytes() == before
    assert window.editor.script_markers.ranges[0][1] == "blue"


def test_save_as_marker_failure_still_restores_ranges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    window = window_with_backups(tmp_path)
    original = tmp_path / "original.txt"
    original.write_text("hello", encoding="utf-8")
    assert window._open_file_path(original)
    window._set_script_marker(window.editor, 0, 5, "pink")
    destination = tmp_path / "new.txt"

    def fail(_path: Path) -> None:
        raise PermissionError("sidecar denied")

    monkeypatch.setattr(window.editor.script_markers, "save", fail)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Ok)
    assert not window._save_to_path(destination)
    session = window.unsaved_backup_manager.load_session()
    assert session is not None
    other = window_with_backups(tmp_path / "other")
    other._restore_unsaved_backup_session(session)
    assert other.current_save_file_path == destination
    assert [(c.selectedText(), color) for c, color in other.editor.script_markers.ranges] == [("hello", "pink")]
    assert other.editor.script_markers.blocked
    assert original.read_text(encoding="utf-8") == "hello"


def test_legacy_recovery_is_archived_before_new_checkpoint(tmp_path: Path) -> None:
    from fileio.unsaved_backup_manager import UnsavedBackup

    backup = tmp_path / "autosave" / "session.json"
    legacy = UnsavedBackupManager(backup)
    assert legacy.save(UnsavedBackup("old draft", "utf-8"))
    before = backup.read_bytes()
    window = window_with_backups(tmp_path)
    window.editor.setPlainText("new draft")
    archives = list((backup.parent / "sessions" / "recovered").glob("legacy-*.json"))
    assert len(archives) == 1 and archives[0].read_bytes() == before
