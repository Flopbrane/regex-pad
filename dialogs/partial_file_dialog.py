"""Read-only, bounded text paging independent of the editable document."""
from __future__ import annotations

from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QCloseEvent, QTextOption
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app_logging import get_logger
from fileio.partial_reader import (
    PartialReader,
    ReadCancelled,
    SourceChangedError,
    TextPage,
)
from fileio.read_policy import MAX_TEXT_FILE_BYTES
from localization.translator import Translator


def choose_file_mode(parent: QWidget, translator: Translator, path: Path, size: int) -> str:
    """Cancel is the default; oversized files offer only bounded viewing."""
    box = QMessageBox(parent)
    box.setWindowTitle(translator.text("partial.title"))
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(translator.text("partial.choose", path=str(path), size=f"{size / 1048576:.1f}"))
    partial = box.addButton(translator.text("partial.open"), QMessageBox.ButtonRole.ActionRole)
    full = box.addButton(translator.text("partial.full"), QMessageBox.ButtonRole.ActionRole)
    full.setEnabled(size <= MAX_TEXT_FILE_BYTES)
    full.setToolTip(translator.text("partial.full_limit"))
    cancel = box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    box.exec()
    clicked = box.clickedButton()
    return "partial" if clicked is partial else "full" if clicked is full else "cancel"


class PageTask(QThread):
    progress = Signal(int)

    def __init__(self, reader: PartialReader | None, path: Path, encoding: str, index: int,
                 parent: QWidget) -> None:
        super().__init__(parent)
        self.reader = reader
        self.path = path
        self.encoding = encoding
        self.index = index
        self.cancel = Event()
        self.page: TextPage | None = None
        self.error: Exception | None = None

    def run(self) -> None:
        try:
            if self.cancel.is_set():
                raise ReadCancelled()
            if self.reader is None:
                self.reader = PartialReader(self.path, self.encoding)
            self.page = self.reader.read_page(self.index, self.cancel, self.progress.emit)
        except (OSError, ValueError, LookupError, MemoryError, ReadCancelled) as error:
            self.error = error


class PartialFileDialog(QDialog):
    """No write operation, editor association, rich HTML or syntax processing."""

    def __init__(self, path: Path, encoding: str, translator: Translator,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.translator = translator
        self.path = path
        self.encoding = encoding
        self.reader: PartialReader | None = None
        self.page: TextPage | None = None
        self.task: PageTask | None = None
        self.closing = False
        self.setWindowTitle(translator.text("partial.title") + " — " + path.name)
        self.resize(900, 650)
        layout = QVBoxLayout(self)
        description = QLabel(translator.text("partial.notice", path=str(path), encoding=encoding))
        description.setTextFormat(Qt.TextFormat.PlainText)
        description.setWordWrap(True)
        layout.addWidget(description)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setUndoRedoEnabled(False)
        self.text.setAcceptDrops(False)
        option = self.text.document().defaultTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.text.document().setDefaultTextOption(option)
        layout.addWidget(self.text)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.previous = QPushButton(translator.text("partial.previous"))
        self.next = QPushButton(translator.text("partial.next"))
        self.number = QSpinBox()
        self.number.setRange(1, 2_147_483_647)
        self.number.setPrefix(translator.text("partial.page_prefix"))
        self.go = QPushButton(translator.text("partial.go"))
        self.restart = QPushButton(translator.text("partial.restart"))
        self.cancel = QPushButton(translator.text("partial.cancel"))
        self.copy = QPushButton(translator.text("partial.copy"))
        self.wrap = QCheckBox(translator.text("partial.wrap"))
        self.wrap.setChecked(True)
        for widget in (self.previous, self.next, self.number, self.go, self.restart):
            buttons.addWidget(widget)
        layout.addLayout(buttons)
        actions = QHBoxLayout()
        for widget in (self.cancel, self.copy, self.wrap):
            actions.addWidget(widget)
        layout.addLayout(actions)
        close = QPushButton(translator.text("partial.close"))
        close.clicked.connect(self.close)
        layout.addWidget(close)
        self.previous.clicked.connect(lambda: self.start(max(0, self.page.index - 1)) if self.page else None)
        self.next.clicked.connect(lambda: self.start(self.page.index + 1) if self.page else None)
        self.go.clicked.connect(lambda: self.start(self.number.value() - 1))
        self.restart.clicked.connect(self.reopen)
        self.cancel.clicked.connect(self.cancel_read)
        self.copy.clicked.connect(self.copy_page)
        self.wrap.toggled.connect(self.set_wrap)
        self._controls()
        self.start(0)

    def set_wrap(self, enabled: bool) -> None:
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if enabled
                                 else QPlainTextEdit.LineWrapMode.NoWrap)

    def _controls(self) -> None:
        idle = self.task is None and not self.closing
        self.previous.setEnabled(idle and self.page is not None and self.page.index > 0)
        self.next.setEnabled(idle and self.page is not None and not self.page.last)
        self.go.setEnabled(idle and self.reader is not None)
        self.number.setEnabled(idle and self.reader is not None)
        self.restart.setEnabled(idle)
        self.cancel.setEnabled(not idle and not self.closing)
        self.copy.setEnabled(idle and self.page is not None)

    def start(self, index: int) -> None:
        if self.task is not None or self.closing:
            return
        task = PageTask(self.reader, self.path, self.encoding, index, self)
        self.task = task
        self.status.setText(self.translator.text("partial.loading", page=index + 1))
        task.progress.connect(self._progress)
        task.finished.connect(self._finished)
        self._controls()
        task.start()

    def _progress(self, index: int) -> None:
        if self.task is not None and not self.closing:
            self.status.setText(self.translator.text("partial.scanning", page=index + 1))

    def _finished(self) -> None:
        task = self.task
        if task is None:
            return
        self.task = None
        if self.closing:
            task.deleteLater()
            self.close()
            return
        self.reader = task.reader
        error = task.error
        if isinstance(error, ReadCancelled) or task.cancel.is_set():
            self.status.setText(self.translator.text("partial.cancelled"))
        elif isinstance(error, IndexError):
            self.status.setText(self.translator.text("partial.past_end"))
        elif error is not None:
            get_logger()(error, "Partial file read failed", action="partial_file_read",
                         context={"load_file_path": self.path, "encoding": self.encoding})
            self.reader = None
            self.page = None
            self.text.clear()
            key = "partial.changed" if isinstance(error, SourceChangedError) else "partial.failed"
            self.status.setText(self.translator.text(key))
        elif task.page is not None:
            self.page = task.page
            self.text.setPlainText(task.page.text)
            self.text.document().setModified(False)
            self.number.setValue(task.page.index + 1)
            self.status.setText(self.translator.text(
                "partial.position", page=task.page.index + 1,
                line=task.page.start.line, column=task.page.start.column,
                end_line=task.page.end.line, end_column=task.page.end.column,
                start=task.page.start.character + 1 if task.page.text else 0,
                end=task.page.end.character,
                last=self.translator.text("partial.last") if task.page.last else "",
            ))
        task.deleteLater()
        self._controls()

    def cancel_read(self) -> None:
        if self.task is not None:
            self.task.cancel.set()

    def reopen(self) -> None:
        self.reader = None
        self.page = None
        self.text.clear()
        self.start(0)

    def copy_page(self) -> None:
        if self.page is not None:
            QApplication.clipboard().setText(self.page.text)

    def reject(self) -> None:
        # Escape also follows the asynchronous close path.
        if self.task is not None:
            self.close()
        else:
            super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.task is not None:
            self.closing = True
            self.cancel_read()
            self.status.setText(self.translator.text("partial.closing"))
            self._controls()
            event.ignore()
            return
        super().closeEvent(event)
