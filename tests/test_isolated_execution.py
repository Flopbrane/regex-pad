"""Exercise cancellation/deadlines with benign sleeping workers, not attack regexes."""

import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from dialogs.operation_guard import DocumentOperationGuard
from editor.text_editor import TextEditor
from localization.translator import Translator
from search.isolated_execution import (
    MAX_PATTERN_CHARS,
    ExecutionStopped,
    WorkerBroker,
    decode,
)
from search.process_limits import ProcessJob
from search.search_engine import SearchEngine, SearchOptions


def delayed_worker(broker: WorkerBroker) -> subprocess.Popen[bytes]:
    # stdin is read before sleeping, so cancellation tests do not fill a pipe.
    process = subprocess.Popen([sys.executable, "-c", "import sys,time; sys.stdin.buffer.readline(); time.sleep(10)"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    broker.process = process
    broker.job = ProcessJob(process.pid)
    return process


def test_deadline_terminates_worker_pair_and_can_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    broker = WorkerBroker()
    processes = []
    def start():
        process = delayed_worker(broker)
        processes.append(process)
        return process
    with monkeypatch.context() as patch:
        patch.setattr(broker, "_start", start)
        started = time.monotonic()
        with pytest.raises(ExecutionStopped, match="time limit"):
            broker.call("search", "find_all", ("abc", "a"), {}, timeout=0.1)
        assert time.monotonic() - started < 3
    assert processes[0].poll() is not None and broker.process is None
    try:
        assert broker.call("search", "find_all", ("abc", "a"), {})[0].text == "a"
    finally:
        broker.close()


@pytest.mark.parametrize("change", ["cancel", "edit", "readonly"])
def test_gui_wait_cancels_without_applying_any_worker_result(monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    editor = TextEditor()
    editor.setPlainText("original")
    editor.document().setModified(False)
    broker = WorkerBroker()
    monkeypatch.setattr(broker, "_start", lambda: delayed_worker(broker))
    guard = DocumentOperationGuard(editor, editor, Translator(Path(__file__).resolve().parents[1] / "resources"))
    def interrupt():
        if change == "edit":
            editor.insertPlainText("user edit")
        elif change == "readonly":
            editor.setReadOnly(True)
        else:
            guard.dialog.cancel()
    QTimer.singleShot(300, interrupt)
    with pytest.raises(ExecutionStopped, match="cancelled or source"):
        broker.call("search", "replace_all", ("original", "original", "replacement"), {},
                    timeout=3, guard_factory=lambda: guard)
    assert "replacement" not in editor.toPlainText()
    if change != "edit":
        assert editor.toPlainText() == "original" and not editor.document().isModified()
        assert not editor.document().isUndoAvailable()
    editor.deleteLater()
    app.processEvents()


def test_oversized_pattern_is_rejected_before_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from search.isolated_execution import BROKER
    monkeypatch.setattr(BROKER, "_start", lambda: pytest.fail("oversized pattern reached worker"))
    with pytest.raises(ExecutionStopped, match="text limit"):
        SearchEngine().find_all("original", "x" * (MAX_PATTERN_CHARS + 1), SearchOptions(regular_expression=True))


def test_unknown_ipc_type_does_not_construct_an_arbitrary_object() -> None:
    with pytest.raises(ValueError, match="Unknown"):
        decode({"type": "unsupported-fixture", "fields": {}})


def test_benign_multiple_matches_and_unicode_remain_exact() -> None:
    engine = SearchEngine()
    source = "😀 alpha / alpha\n"
    result = engine.replace_all(source, r"(alpha)", "$1-済", SearchOptions(regular_expression=True))
    assert result.text == "😀 alpha-済 / alpha-済\n" and result.count == 2


def test_broker_crash_never_returns_partial_data(monkeypatch: pytest.MonkeyPatch) -> None:
    broker = WorkerBroker()
    def start():
        process = subprocess.Popen([sys.executable, "-c", "raise SystemExit(7)"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        broker.process = process
        broker.job = ProcessJob(process.pid)
        return process
    monkeypatch.setattr(broker, "_start", start)
    with pytest.raises(ExecutionStopped):
        broker.call("search", "find_all", ("original", "o"), {})
    assert broker.process is None


@pytest.mark.parametrize("operation", ["find_next", "find_previous", "replace_current", "replace_all", "highlights"])
def test_search_actions_preserve_document_on_worker_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str,
) -> None:
    from main import MainWindow
    from search.isolated_execution import BROKER
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    source = "original original"
    window.editor.setPlainText(source)
    window.editor.document().setModified(False)
    before_undo = window.editor.document().isUndoAvailable()
    def stop(*args, **kwargs):
        raise ExecutionStopped("benign fixture stopped")
    monkeypatch.setattr(BROKER, "call", stop)
    try:
        options = SearchOptions(regular_expression=True)
        if operation == "replace_current":
            cursor = window.editor.textCursor()
            cursor.select(cursor.SelectionType.Document)
            window.editor.setTextCursor(cursor)
            window.replace_current("original original", "changed", options)
        elif operation == "replace_all":
            window.replace_all("original", "changed", options)
        elif operation == "highlights":
            window.update_search_highlights("original", options)
        else:
            getattr(window, operation)("original", options)
        assert window.editor.toPlainText() == source and not window.editor.document().isModified()
        assert window.editor.document().isUndoAvailable() == before_undo
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()
