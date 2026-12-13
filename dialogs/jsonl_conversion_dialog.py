"""Review a complete JSON-to-JSONL conversion without automatic file writes."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from editor.auto_indent import IndentError
from editor.jsonl_conversion import convert_to_jsonl
from editor.text_editor import TextEditor


class JsonlConversionDialog(QDialog):
    def __init__(self, source: str, text: Callable[..., str], parent: QWidget) -> None:
        conversion = convert_to_jsonl(source)
        super().__init__(parent)
        self.conversion = conversion
        self.setWindowTitle(text('jsonl_convert.title'))
        layout = QVBoxLayout(self)
        hint = QLabel(text('jsonl_convert.hint'), self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(QLabel(text('jsonl_convert.count', count=self.conversion.record_count), self))
        self.preview = QPlainTextEdit(self)
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setPlainText(self.conversion.text)
        layout.addWidget(self.preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel,
                                   parent=self)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(850, 400)


def review_jsonl_conversion(
    editor: TextEditor, current_editor: Callable[[], TextEditor | None], text: Callable[..., str],
    parent: QWidget, set_jsonl_mode: Callable[[], None],
) -> None:
    if editor.isReadOnly():
        return
    source, document = editor.toPlainText(), editor.document()
    revision = document.revision()
    try:
        dialog = JsonlConversionDialog(source, text, parent)
    except IndentError as error:
        line = source.count('\n', 0, error.position) + 1
        column = error.position - source.rfind('\n', 0, error.position)
        QMessageBox.warning(parent, text('jsonl_convert.title'), text(
            'indent.error', line=line, column=column, detail=text(error.key, **error.values),
        ))
        return
    try:
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            fresh = (current_editor() is editor and editor.document() is document
                     and document.revision() == revision and editor.toPlainText() == source and not editor.isReadOnly())
        except RuntimeError:
            fresh = False
        if not fresh:
            QMessageBox.warning(parent, text('jsonl_convert.title'), text('jsonl_convert.stale'))
            return
        if dialog.conversion.text != source:
            cursor = editor.textCursor()
            cursor.beginEditBlock()
            try:
                cursor.select(QTextCursor.SelectionType.Document)
                cursor.insertText(dialog.conversion.text)
            finally:
                cursor.endEditBlock()
            editor.setTextCursor(cursor)
        set_jsonl_mode()
    finally:
        dialog.deleteLater()
