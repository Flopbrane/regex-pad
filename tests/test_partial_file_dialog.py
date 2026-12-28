"""Read-only UI, safe close and isolation from editable drafts."""
import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPlainTextEdit

import main as main_module
from dialogs.partial_file_dialog import PageTask, PartialFileDialog, choose_file_mode
from fileio import partial_reader, read_policy
from fileio.partial_reader import PartialReader, ReadCancelled
from localization.translator import Translator
from main import MainWindow


def wait_for(predicate):
    deadline = time.monotonic() + 10
    while not predicate() and time.monotonic() < deadline:
        QApplication.processEvents()
        QTest.qWait(2)
    assert predicate()


@pytest.fixture
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def test_wrap_copy_and_read_only(app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(partial_reader, "PAGE_CHARACTERS", 7)
    path = tmp_path / "input.wp_html"
    original = "<p>日本語😀</p>\r\n" * 8
    raw = original.encode("utf-8")
    path.write_bytes(raw)
    dialog = PartialFileDialog(path, "utf-8", Translator(Path("resources"), "ja"))
    dialog.show()
    wait_for(lambda: dialog.task is None)
    assert dialog.page is not None and dialog.page.text == original[:7]
    assert dialog.text.isReadOnly()
    assert not dialog.text.isUndoRedoEnabled()
    assert dialog.text.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
    QTest.keyClicks(dialog.text, "no-edit")
    assert dialog.page.text == original[:7]
    dialog.wrap.setChecked(False)
    assert dialog.text.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap
    dialog.copy_page()
    assert app.clipboard().text() == original[:7]
    dialog.next.click()
    wait_for(lambda: dialog.task is None)
    assert dialog.page.text == original[7:14]
    dialog.copy_page()
    assert app.clipboard().text() == original[7:14]
    dialog.previous.click()
    wait_for(lambda: dialog.task is None)
    assert dialog.page.index == 0
    assert path.read_bytes() == raw
    assert dialog.close()


@pytest.mark.parametrize("close_method", ["close", "escape"])
def test_close_cancels_worker_before_deletion(app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, close_method: str):
    def run(task):
        task.cancel.wait(5)
        task.error = ReadCancelled()

    monkeypatch.setattr(PageTask, "run", run)
    dialog = PartialFileDialog(tmp_path / "input.txt", "utf-8", Translator(Path("resources")))
    dialog.show()
    task = dialog.task
    assert task is not None
    closed = []
    dialog.finished.connect(closed.append)
    if close_method == "escape":
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
    else:
        assert not dialog.close()
    assert task.cancel.is_set()
    wait_for(lambda: dialog.task is None)
    assert closed


def test_source_change_clears_stale_content_and_allows_explicit_reload(app, tmp_path: Path):
    path = tmp_path / "input.txt"
    path.write_text("original", encoding="utf-8")
    dialog = PartialFileDialog(path, "utf-8", Translator(Path("resources"), "ja"))
    wait_for(lambda: dialog.task is None)
    assert dialog.page is not None
    path.write_text("updated content", encoding="utf-8")
    dialog.start(0)
    wait_for(lambda: dialog.task is None)
    assert dialog.page is None and dialog.reader is None
    assert dialog.text.toPlainText() == ""
    assert not dialog.copy.isEnabled()
    assert dialog.status.text() == dialog.translator.text("partial.changed")
    dialog.reopen()
    wait_for(lambda: dialog.task is None)
    assert dialog.page is not None and dialog.page.text == "updated content"
    dialog.close()


@pytest.mark.parametrize("choice", ["partial", "cancel", "full"])
def test_open_mode_preserves_draft_and_full_limit(app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, choice: str):
    monkeypatch.setattr(read_policy, "PARTIAL_VIEW_BYTES", 4)
    monkeypatch.setattr(read_policy, "MAX_TEXT_FILE_BYTES", 16)
    path = tmp_path / "input.txt"
    path.write_text("x" * 17, encoding="utf-8")
    window = MainWindow(settings_path=tmp_path / "settings.json",
                        unsaved_backup_path=tmp_path / "backup.json", restore_unsaved_backup=False)
    window.editor.setPlainText("draft")
    window.editor.insertPlainText("!")
    window.editor.script_markers.add(0, 2, "pink")
    document = window.editor.document()
    before = (window.editor.toPlainText(), document.revision(), document.availableUndoSteps(),
              window.editor.script_markers.dirty, window.tab_widget.count(), window.current_save_file_path)
    monkeypatch.setattr(main_module, "choose_file_mode", lambda *args: choice)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    monkeypatch.setattr(window.file_manager, "load_text", lambda *args, **kwargs: pytest.fail("No full read"))
    assert not window._open_file_path(path)
    if choice == "partial":
        assert len(window._partial_file_dialogs) == 1
        dialog = next(iter(window._partial_file_dialogs))
        wait_for(lambda: dialog.task is None)
        assert dialog.page is not None and dialog.page.text == "x" * 17
        dialog.close()
        assert not window._partial_file_dialogs
    assert warnings == [] if choice != "full" else len(warnings) == 1
    after = (window.editor.toPlainText(), document.revision(), document.availableUndoSteps(),
             window.editor.script_markers.dirty, window.tab_widget.count(), window.current_save_file_path)
    assert before == after
    document.setModified(False)
    window.editor.script_markers.dirty = False
    window.close()


def test_open_mode_choice_disables_full_over_limit(app, monkeypatch: pytest.MonkeyPatch):
    translator = Translator(Path("resources"))

    def inspect(box):
        full = next(button for button in box.buttons() if button.text() == translator.text("partial.full"))
        assert not full.isEnabled()
        assert box.defaultButton() == box.button(QMessageBox.StandardButton.Cancel)
        return 0

    monkeypatch.setattr(QMessageBox, "exec", inspect)
    assert choose_file_mode(QPlainTextEdit(), translator, Path("large.txt"), 65 * 1024 * 1024) == "cancel"


def test_cancel_and_out_of_range_retain_displayed_page(app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "input.txt"
    path.write_text("original", encoding="utf-8")
    dialog = PartialFileDialog(path, "utf-8", Translator(Path("resources")))
    wait_for(lambda: dialog.task is None)
    original = dialog.page
    dialog.start(100)
    wait_for(lambda: dialog.task is None)
    assert dialog.page is original
    assert dialog.status.text() == dialog.translator.text("partial.past_end")

    def run(task):
        task.cancel.wait(5)
        task.error = ReadCancelled()

    monkeypatch.setattr(PageTask, "run", run)
    dialog.start(10)
    dialog.cancel.click()
    wait_for(lambda: dialog.task is None)
    assert dialog.page is original
    assert dialog.text.toPlainText() == "original"
    dialog.close()


def test_initial_memory_failure_is_contained(app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def fail(*args, **kwargs):
        raise MemoryError("synthetic only")

    path = tmp_path / "input.txt"
    path.write_text("original", encoding="utf-8")
    monkeypatch.setattr(PartialReader, "read_page", fail)
    dialog = PartialFileDialog(path, "utf-8", Translator(Path("resources")))
    wait_for(lambda: dialog.task is None)
    assert dialog.page is None
    assert dialog.task is None
    assert dialog.status.text() == dialog.translator.text("partial.failed")
    assert path.read_text(encoding="utf-8") == "original"
    dialog.close()


@pytest.mark.parametrize("size", [2 * 1024 * 1024 - 1, 2 * 1024 * 1024, 2 * 1024 * 1024 + 1])
def test_real_two_mib_choice_boundary(app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: int):
    path = tmp_path / "input.txt"
    with path.open("wb") as stream:
        stream.seek(size - 1)
        stream.write(b"x")
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    choices = []
    monkeypatch.setattr(main_module, "choose_file_mode", lambda *args: choices.append(args[-1]) or "cancel")
    monkeypatch.setattr(window.file_manager, "load_text", lambda *args, **kwargs: "stub")
    assert window._open_file_path(path) == (size < 2 * 1024 * 1024)
    assert choices == ([] if size < 2 * 1024 * 1024 else [size])
    window.close()
    path.unlink()


def test_main_close_waits_for_partial_worker(app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def run(task):
        task.cancel.wait(5)
        task.error = ReadCancelled()

    monkeypatch.setattr(PageTask, "run", run)
    monkeypatch.setattr(read_policy, "PARTIAL_VIEW_BYTES", 4)
    monkeypatch.setattr(main_module, "choose_file_mode", lambda *args: "partial")
    path = tmp_path / "input.txt"
    path.write_text("original", encoding="utf-8")
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    window.show()
    window._open_file_path(path)
    assert not window.close()
    wait_for(lambda: not window._partial_file_dialogs and not window.isVisible())
