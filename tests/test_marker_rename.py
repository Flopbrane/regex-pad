"""External rename recognition requires identity and preserves conflicting JSON."""
import json
import shutil
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from editor.text_editor import TextEditor
from main import MainWindow


def marked_file(tmp_path: Path) -> tuple[Path, TextEditor]:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / "old.txt"
    path.write_text("hello", encoding="utf-8")
    editor = TextEditor()
    editor.setPlainText("hello")
    editor.script_markers.load(path)
    editor.script_markers.add(0, 5, "pink")
    editor.script_markers.save(path)
    return path, editor


def test_reopen_text_only_rename_preserves_old_json(tmp_path: Path) -> None:
    path, editor = marked_file(tmp_path)
    old_sidecar = editor.script_markers.sidecar(path)
    before = old_sidecar.read_bytes()
    renamed = path.with_name("new.txt")
    path.rename(renamed)
    other = TextEditor()
    other.setPlainText("hello")
    markers = other.script_markers
    assert markers.load(renamed) is None
    assert markers.ranges[0][0].selectedText() == "hello"
    assert old_sidecar.read_bytes() == before
    assert not markers.sidecar(renamed).exists()
    markers.save(renamed)
    assert old_sidecar.read_bytes() == before
    assert json.loads(markers.sidecar(renamed).read_text(encoding="utf-8"))["source_file"] == "new.txt"


@pytest.mark.parametrize("paired", [False, True])
def test_save_open_editor_follows_rename_without_recreating_old_file(tmp_path: Path, paired: bool) -> None:
    path, editor = marked_file(tmp_path)
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    assert window._open_file_path(path)
    renamed = path.with_name("new.txt")
    path.rename(renamed)
    if paired:
        editor.script_markers.sidecar(path).rename(editor.script_markers.sidecar(renamed))
    window.editor.insertPlainText("!")
    assert window.save_file()
    assert window.current_save_file_path == renamed
    assert not path.exists()
    assert renamed.read_text(encoding="utf-8") == "!hello"
    assert editor.script_markers.sidecar(renamed).is_file()


@pytest.mark.parametrize("legacy", [False, True])
def test_copied_pair_never_auto_binds_to_original_identity(tmp_path: Path, legacy: bool) -> None:
    path, editor = marked_file(tmp_path)
    copied = path.with_name("copy.txt")
    shutil.copyfile(path, copied)
    sidecar = editor.script_markers.sidecar(copied)
    payload = json.loads(editor.script_markers.sidecar(path).read_text(encoding="utf-8"))
    if legacy:
        del payload["source_identity"]
    sidecar.write_text(json.dumps(payload), encoding="utf-8")
    before = sidecar.read_bytes()
    other = TextEditor()
    other.setPlainText("hello")
    assert other.script_markers.load(copied) is not None
    assert not other.script_markers.ranges
    assert sidecar.read_bytes() == before


def test_changed_old_json_and_new_destination_are_preserved(tmp_path: Path) -> None:
    path, editor = marked_file(tmp_path)
    renamed = path.with_name("new.txt")
    path.rename(renamed)
    old = editor.script_markers.sidecar(path)
    old.write_bytes(b"changed")
    with pytest.raises(FileExistsError):
        editor.script_markers.save(renamed)
    assert old.read_bytes() == b"changed"
    assert not editor.script_markers.sidecar(renamed).exists()


def test_missing_or_edited_rename_is_not_silently_recreated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, _editor = marked_file(tmp_path)
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    assert window._open_file_path(path)
    renamed = path.with_name("new.txt")
    path.rename(renamed)
    renamed.write_text("external edit", encoding="utf-8")
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Ok)
    assert not window.save_file()
    assert not path.exists()
    assert renamed.read_text(encoding="utf-8") == "external edit"


def test_old_name_reused_by_another_file_is_not_overwritten(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, _editor = marked_file(tmp_path)
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    assert window._open_file_path(path)
    renamed = path.with_name("new.txt")
    path.rename(renamed)
    path.write_text("unrelated file", encoding="utf-8")
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Ok)
    assert not window.save_file()
    assert path.read_text(encoding="utf-8") == "unrelated file"
    assert renamed.read_text(encoding="utf-8") == "hello"


def test_migration_never_clobbers_a_new_destination(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    path, editor = marked_file(tmp_path)
    renamed = path.with_name("new.txt")
    path.rename(renamed)
    old_json = editor.script_markers.sidecar(path)
    before = old_json.read_bytes()
    destination = editor.script_markers.sidecar(renamed)
    original_link = os.link

    def concurrent_create(source: str, target: Path) -> None:
        destination.write_bytes(b"another window")
        original_link(source, target)

    monkeypatch.setattr(os, "link", concurrent_create)
    with pytest.raises(FileExistsError):
        editor.script_markers.save(renamed)
    assert old_json.read_bytes() == before
    assert destination.read_bytes() == b"another window"


def test_legacy_rename_requires_explicit_repair(tmp_path: Path) -> None:
    from PySide6.QtGui import QTextCursor

    from dialogs.marker_repair_dialog import MarkerRepairDialog

    path, editor = marked_file(tmp_path)
    sidecar = editor.script_markers.sidecar(path)
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    del data["source_identity"]
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    renamed = path.with_name("new.txt")
    path.rename(renamed)
    sidecar.rename(editor.script_markers.sidecar(renamed))
    assert editor.script_markers.load(renamed) is not None
    dialog = MarkerRepairDialog(editor, renamed, lambda key: key)
    cursor = dialog.source.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    dialog.source.setTextCursor(cursor)
    dialog._assign()
    dialog.accept()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert json.loads(editor.script_markers.sidecar(renamed).read_text(encoding="utf-8"))["source_file"] == "new.txt"
