"""Read refusals preserve drafts, history, markers and file identity."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from dialogs.frame_design_dialog import FrameDesignDialog
from editor.edit_mode import EditMode
from fileio import read_policy
from main import MainWindow


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    app = QApplication.instance() or QApplication([])
    assert app is not None
    monkeypatch.setattr(read_policy, "WARN_TEXT_FILE_BYTES", 4)
    monkeypatch.setattr(read_policy, "MAX_TEXT_FILE_BYTES", 16)
    instance = MainWindow(settings_path=tmp_path / "settings.json",
                          unsaved_backup_path=tmp_path / "autosave.json",
                          restore_unsaved_backup=False)
    instance.editor.setPlainText("original draft")
    instance.editor.insertPlainText("edit")
    instance.editor.script_markers.add(0, 3, "pink")
    yield instance
    for index in range(instance.tab_widget.count()):
        editor = instance._editor_at(index)
        assert editor is not None
        editor.document().setModified(False)
        editor.script_markers.dirty = False
    instance.close()


def snapshot(window):
    editor = window.editor
    cursor = editor.textCursor()
    return (editor.toPlainText(), editor.document().isModified(),
            editor.document().revision(), editor.document().availableUndoSteps(),
            cursor.position(), cursor.anchor(), window.tab_widget.count(),
            window.current_save_file_path, window.current_encoding,
            [(c.selectionStart(), c.selectionEnd(), color) for c, color in editor.script_markers.ranges],
            editor.script_markers.dirty)


@pytest.mark.parametrize("kind", ["decline", "oversize", "font", "memory", "growth"])
def test_open_refusal_preserves_editor(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str):
    path = tmp_path / ("dummy.ttf" if kind == "font" else "input.txt")
    path.write_bytes(b"x" * (17 if kind == "oversize" else 4))
    before = snapshot(window)
    questions, warnings = [], []

    def question(*args):
        questions.append(args)
        assert args[-1] == QMessageBox.StandardButton.No
        if kind == "growth":
            path.write_bytes(b"x" * 17)
        return QMessageBox.StandardButton.No if kind == "decline" else QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", question)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    if kind == "memory":
        def fail(*args, **kwargs):
            raise MemoryError("synthetic only")
        monkeypatch.setattr(window.file_manager, "load_text", fail)
    elif kind in {"decline", "oversize", "font"}:
        def unexpected_read(*args, **kwargs):
            pytest.fail("Refused file must not be read")
        monkeypatch.setattr(window.file_manager, "load_text", unexpected_read)
    assert not window._open_file_path(path)
    assert snapshot(window) == before
    assert len(warnings) == (0 if kind == "decline" else 1)
    assert len(questions) == (0 if kind in {"oversize", "font"} else 1)


@pytest.mark.parametrize("size", [3, 4, 16])
def test_open_boundaries(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: int):
    path = tmp_path / "input.txt"
    path.write_bytes(b"x" * size)
    questions = []
    old_editor = window.editor
    old_text = old_editor.toPlainText()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: questions.append(args) or QMessageBox.StandardButton.Yes)
    assert window._open_file_path(path)
    assert window.editor.toPlainText() == "x" * size
    assert old_editor.toPlainText() == old_text
    assert len(questions) == (0 if size < 4 else 1)


def test_growth_across_unapproved_threshold_is_refused(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "input.txt"
    path.write_bytes(b"xxxxx")
    before = snapshot(window)
    original_inspect = read_policy.inspect_text_file
    calls = []

    def inspect(path):
        calls.append(path)
        return 3 if len(calls) == 1 else original_inspect(path)

    monkeypatch.setattr(read_policy, "inspect_text_file", inspect)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: pytest.fail("No approval for the initial small file"))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    assert not window._open_file_path(path)
    assert warnings
    assert snapshot(window) == before


@pytest.mark.parametrize("operation", ["reload", "backup"])
def test_existing_document_read_cancel(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str):
    path = tmp_path / "original.txt"
    path.write_bytes(b"xxxx")
    window._set_current_file_state(path, "utf-8")
    before = snapshot(window)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    if operation == "reload":
        monkeypatch.setattr(window, "_confirm_reload_current_file", lambda: True)
        window.reload_file()
    else:
        window.unsaved_backup_enabled = False
        monkeypatch.setattr(window.file_backup_manager, "backups_for_file", lambda path: [path])
        monkeypatch.setattr(window, "_confirm_discard_changes", lambda: True)
        monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
        window.restore_file_backup()
    assert snapshot(window) == before


def test_all_files_save_keeps_custom_extension(window, tmp_path: Path):
    dialog = QFileDialog(window)
    dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
    dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    window._configure_save_file_types(dialog)
    all_files = window.translator.text("dialog.save_all_files") + " (*)"
    assert all_files in dialog.nameFilters()
    dialog.selectNameFilter(all_files)
    dialog.filterSelected.emit(all_files)
    assert dialog.defaultSuffix() == ""
    assert not dialog.testOption(QFileDialog.Option.DontConfirmOverwrite)
    for filename in ("draft.custom", "no_extension"):
        path = tmp_path / filename
        dialog.selectFile(str(path))
        assert Path(dialog.selectedFiles()[0]) == path
        assert window._save_to_path(path)
        assert path.read_text(encoding="utf-8") == window.editor.toPlainText()
    dialog.close()


def test_preset_refusal_keeps_design(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    dialog = FrameDesignDialog("body", 0, 4, EditMode.HTML, window.translator)
    before = dialog.design.to_json()
    path = tmp_path / "preset.json"
    path.write_bytes(b"x" * 17)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), "JSON (*.json)"))
    dialog._preset_file(False)
    assert dialog.design.to_json() == before
    assert dialog.status.text() == dialog.text("frame_designer.preset_error")
    dialog.close()
