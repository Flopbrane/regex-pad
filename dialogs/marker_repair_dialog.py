"""Review and reassign stored marker ranges after external edits."""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from editor.script_markers import COLORS
from editor.text_editor import TextEditor


@dataclass
class RepairItem:
    original: str | None
    color: str
    start: int | None = None
    end: int | None = None
    replacement: str | None = None


class MarkerRepairDialog(QDialog):
    """Keep old JSON intact until every marker is explicitly assigned or removed."""

    def __init__(self, editor: TextEditor, path: Path, text: Callable[[str], str], parent: QWidget | None = None, encoding: str = "utf-8") -> None:
        super().__init__(parent)
        self.editor = editor
        self.path = path
        self.text = text
        self.initial_text = editor.toPlainText()
        if editor.document().isModified():
            raise ValueError(text('marker_repair.save_first'))
        self.source_bytes = path.read_bytes()
        disk_document = QTextDocument()
        disk_document.setPlainText(self.source_bytes.decode(encoding))
        if disk_document.toPlainText() != self.initial_text:
            raise ValueError(text('marker_repair.source_changed'))
        sidecar = editor.script_markers.sidecar(path)
        self.sidecar_bytes = sidecar.read_bytes()
        data = json.loads(self.sidecar_bytes.decode('utf-8'))
        if (not isinstance(data, dict) or data.get('version') != 1
                or not isinstance(data.get('source_file'), str) or Path(data['source_file']).name != data['source_file']
                or set(data) - {'version', 'source_file', 'position_units', 'text_sha256', 'markers', 'source_identity'}):
            raise ValueError(text('marker_repair.invalid_file'))
        entries = data.get('markers')
        if not isinstance(entries, list):
            raise TypeError(text('marker_repair.invalid_file'))
        self.items: list[RepairItem] = []
        for entry in entries:
            if (not isinstance(entry, dict) or entry.get('color') not in COLORS
                    or not isinstance(entry.get('text', ''), str)
                    or set(entry) - {'start_line', 'start_column', 'end_line', 'end_column', 'color', 'text'}):
                raise ValueError(text('marker_repair.invalid_file'))
            self.items.append(RepairItem(entry.get('text'), entry['color']))
        self.setWindowTitle(text('marker_repair.title'))
        self.resize(1000, 650)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text('marker_repair.instructions')))
        if data['source_file'] != path.name:
            notice = QLabel(f"{data['source_file']} → {path.name}")
            notice.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(notice)
        splitter = QSplitter(self)
        self.list = QListWidget(splitter)
        splitter.addWidget(self.list)
        self.source = QPlainTextEdit(splitter)
        self.source.setReadOnly(True)
        self.source.setPlainText(self.initial_text)
        splitter.addWidget(self.source)
        splitter.setSizes([400, 600])
        layout.addWidget(splitter)
        controls = QHBoxLayout()
        controls.addWidget(QLabel(text('marker_repair.color')))
        self.color = QComboBox(self)
        for color in COLORS:
            self.color.addItem(text('script_marker.' + color), color)
        controls.addWidget(self.color)
        self.assign = QPushButton(text('marker_repair.assign'), self)
        self.remove = QPushButton(text('marker_repair.remove'), self)
        controls.addWidget(self.assign)
        controls.addWidget(self.remove)
        layout.addLayout(controls)
        self.status = QLabel(self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(text('marker_repair.apply'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.list.currentRowChanged.connect(self._select)
        self.color.currentIndexChanged.connect(self._change_color)
        self.assign.clicked.connect(self._assign)
        self.remove.clicked.connect(self._remove)
        self._render()
        if self.items:
            self.list.setCurrentRow(0)

    def _render(self) -> None:
        row = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        for item in self.items:
            state = self.text('marker_repair.assigned' if item.start is not None else 'marker_repair.pending')
            original = item.original if item.original is not None else self.text('marker_repair.no_text')
            replacement = f"\n  <new_text>{escape(item.replacement)}</new_text>" if item.replacement is not None else ""
            self.list.addItem(f'<marker color="{item.color}" status="{state}">\n  <text>{escape(original)}</text>{replacement}\n</marker>')
        if 0 <= row < len(self.items):
            self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self._select(self.list.currentRow())

    def _select(self, row: int) -> None:
        valid = 0 <= row < len(self.items)
        self.color.setEnabled(valid)
        self.assign.setEnabled(valid)
        self.remove.setEnabled(valid)
        if valid:
            self.color.blockSignals(True)
            self.color.setCurrentIndex(self.color.findData(self.items[row].color))
            self.color.blockSignals(False)

    def _change_color(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.items):
            self.items[row].color = self.color.currentData()
            self._render()

    def _assign(self) -> None:
        row = self.list.currentRow()
        cursor = self.source.textCursor()
        if not (0 <= row < len(self.items)) or not cursor.hasSelection():
            self.status.setText(self.text('marker_repair.select_text'))
            return
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        if any(other.start is not None and other.end is not None and other.start < end and start < other.end
               for index, other in enumerate(self.items) if index != row):
            self.status.setText(self.text('marker_repair.overlap'))
            return
        item = self.items[row]
        item.start, item.end = start, end
        item.replacement = cursor.selection().toPlainText()
        self.status.setText(self.text('marker_repair.assigned'))
        self._render()

    def _remove(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.items):
            self.items.pop(row)
            self._render()
            if self.items:
                self.list.setCurrentRow(min(row, len(self.items) - 1))

    def accept(self) -> None:
        if any(item.start is None or item.end is None for item in self.items):
            self.status.setText(self.text('marker_repair.unresolved'))
            return
        marker = self.editor.script_markers
        try:
            if self.editor.document().isModified() or self.editor.toPlainText() != self.initial_text or self.path.read_bytes() != self.source_bytes:
                raise ValueError(self.text('marker_repair.source_changed'))
            if marker.sidecar(self.path).read_bytes() != self.sidecar_bytes:
                raise ValueError(self.text('marker_repair.sidecar_changed'))
            previous = (marker.ranges, marker.path, marker.blocked, marker.dirty, marker._sidecar_data)
            ranges: list[tuple[QTextCursor, str]] = []
            for item in self.items:
                assert item.start is not None and item.end is not None
                cursor = QTextCursor(self.editor.document())
                cursor.setPosition(item.start)
                cursor.setPosition(item.end, QTextCursor.MoveMode.KeepAnchor)
                ranges.append((cursor, item.color))
            marker.ranges = ranges
            marker.path = self.path
            marker.blocked = False
            marker.dirty = True
            marker._sidecar_data = self.sidecar_bytes
            try:
                marker.save(self.path)
            except (OSError, ValueError):
                marker.ranges, marker.path, marker.blocked, marker.dirty, marker._sidecar_data = previous
                raise
            marker._history.clear()
            marker._snapshot()
            self.editor._apply_extra_selections()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, self.text('script_marker.warning'), str(error))
            return
        super().accept()
