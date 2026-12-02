# pylint: disable=E0611,C0301,C0103
"""選択した見出しのソース編集と簡易描画を同期するウインドウ。"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from html import escape, unescape

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextBlock, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextDocumentLayout,
    QPlainTextEdit,
    QSplitter,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from editor.edit_mode import EditMode
from editor.heading_outline import Heading, parse_headings
from editor.text_editor import TextEditor


class HeadingTraceDialog(QDialog):
    """元のQTextDocumentを共有し、選択中の節を即時に簡易描画する。"""

    def __init__(self, editor: TextEditor, mode: EditMode, text: Callable[[str], str], parent: QWidget) -> None:
        super().__init__(parent)
        self.editor: TextEditor = editor
        self.mode: EditMode = mode
        self.text: Callable[[str], str] = text
        self._headings: list[Heading] = []
        self._positions: list[QTextCursor] = []
        self._heading_ends: list[QTextCursor] = []
        self._selected_index = -1
        self._updating_tree = False
        self.setWindowTitle(text("trace.title"))
        self.resize(1050, 740)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text("trace.description"), self))
        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(self._select_item)
        layout.addWidget(self.tree, 2)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        code_box = QWidget(split)
        code_layout = QVBoxLayout(code_box)
        code_layout.addWidget(QLabel(text("trace.code"), code_box))
        self.code = QPlainTextEdit(code_box)
        self.code.setDocument(editor.document())
        code_layout.addWidget(self.code)
        split.addWidget(code_box)
        preview_box = QWidget(split)
        preview_layout = QVBoxLayout(preview_box)
        preview_layout.addWidget(QLabel(text("trace.preview"), preview_box))
        self.preview = QTextBrowser(preview_box)
        self.preview.setOpenExternalLinks(False)
        preview_layout.addWidget(self.preview)
        split.addWidget(preview_box)
        split.setSizes([520, 520])
        layout.addWidget(split, 5)
        footer = QHBoxLayout()
        self.status = QLabel(text("trace.limit"), self)
        self.status.setWordWrap(True)
        footer.addWidget(self.status)
        layout.addLayout(footer)

        self._refresh_headings()
        editor.document().contentsChange.connect(self._source_changed)
        editor.destroyed.connect(self.close)

    def _refresh_headings(self) -> None:
        """構造が変わった時に見出しを再解析し、選択を元の行に近づける。"""
        previous: int = (self._positions[self._selected_index].position()
                    if 0 <= self._selected_index < len(self._headings) else self.editor.textCursor().position())
        self._headings = parse_headings(self.editor.toPlainText(), self.mode)
        self._positions = []
        self._heading_ends = []
        for heading in self._headings:
            anchor = QTextCursor(self.editor.document())
            anchor.setPosition(self.editor.text_position_to_cursor_position(heading.start_position))
            self._positions.append(anchor)
            ending = QTextCursor(self.editor.document())
            ending.setPosition(self.editor.text_position_to_cursor_position(heading.end_position))
            self._heading_ends.append(ending)
        self._updating_tree = True
        self.tree.clear()
        for heading in self._headings:
            QTreeWidgetItem(self.tree, [f"H{heading.level} · {heading.title}"])
        self._updating_tree = False
        if not self._headings:
            self._selected_index = -1
            self.preview.clear()
            return
        self._selected_index: int = min(range(len(self._headings)),
                                   key=lambda index: abs(self._headings[index].start_position - previous))
        item: QTreeWidgetItem | None = self.tree.topLevelItem(self._selected_index)
        if item is not None:
            self.tree.setCurrentItem(item)
        self._update_preview()
        self._update_trace_status()

    def _select_item(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._updating_tree:
            return
        index: int = self.tree.indexOfTopLevelItem(item)
        if index < 0:
            return
        self._selected_index = index
        position: int = self._positions[index].position()
        for target in (self.code, self.editor):
            cursor: QTextCursor = target.textCursor()
            cursor.setPosition(position)
            target.setTextCursor(cursor)
            target.centerCursor()
        self._update_preview()
        self._update_trace_status()

    def _source_changed(self, position: int, removed: int, added: int) -> None:
        """通常の本文変更は選択中の節だけ再描画する。"""
        if self._selected_index < 0:
            self._refresh_headings()
            return
        block: QTextBlock = self.editor.document().findBlock(position)
        snippet: str = block.text() if block.isValid() else ""
        inside_heading: bool = any(start.position() <= position <= end.position()
                             for start, end in zip(self._positions, self._heading_ends, strict=True))
        if removed > 1 or added > 1 or inside_heading or re.search(r"</?h[1-6]\b|<!--|-->", snippet, re.IGNORECASE):
            self._refresh_headings()
        else:
            self._update_preview()

    def _update_preview(self) -> None:
        if not 0 <= self._selected_index < len(self._headings):
            return
        document: QTextDocument = self.editor.document()
        start: int = self._positions[self._selected_index].position()
        end: int = (self._positions[self._selected_index + 1].position()
               if self._selected_index + 1 < len(self._headings) else document.characterCount() - 1)
        cursor = QTextCursor(document)
        cursor.setPosition(start)
        cursor.setPosition(max(start, end), QTextCursor.MoveMode.KeepAnchor)
        section: str = cursor.selectedText().replace("\u2029", "\n")
        if self.mode is EditMode.MARKDOWN:
            section = "<pre>" + escape(section) + "</pre>"
        self.preview.setHtml("<html><body>" + section + "</body></html>")

    def _update_trace_status(self) -> None:
        """選択した見出しのリンク先とブロックanchorを参照用に表示する。"""
        if not 0 <= self._selected_index < len(self._headings):
            return
        source: str = self.editor.toPlainText()
        heading: Heading = self._headings[self._selected_index]
        anchor: str | None = heading.anchor_id
        if not anchor:
            self.status.setText(self.text("trace.no_id"))
            return
        prefix: str = source[max(0, heading.start_position - 500):heading.start_position]
        comment: re.Match[str] | None = re.search(r"<!-- wp:heading(?:\s+(\{[^\n]*\}))?\s*-->\s*$", prefix)
        block_anchor: str | None = None
        if comment is not None and comment.group(1):
            try:
                attributes = json.loads(comment.group(1))
                block_anchor = attributes.get("anchor") if isinstance(attributes, dict) else None
            except json.JSONDecodeError:
                block_anchor = self.text("trace.invalid_anchor")
        href_count: int = sum(unescape(match.group(2)) == anchor for match in re.finditer(
            r"\bhref\s*=\s*(['\"])#(.*?)\1", source, re.IGNORECASE,
        ))
        details: str = f"id=\"{anchor}\" · href=#{anchor} ({href_count})"
        if comment is not None:
            details += f" · anchor={block_anchor or self.text('trace.missing_anchor')}"
            if block_anchor != anchor:
                details += " · " + self.text("trace.mismatch")
        self.status.setText(details + "\n" + self.text("trace.limit"))

    def closeEvent(self, event) -> None:
        """閉じる時に元のQTextDocumentを復帰させる。"""
        try:
            self.editor.document().contentsChange.disconnect(self._source_changed)
            self.editor.destroyed.disconnect(self.close)
        except (RuntimeError, TypeError):
            pass
        detached = QTextDocument(self.code)
        detached.setDocumentLayout(QPlainTextDocumentLayout(detached))
        self.code.setDocument(detached)
        super().closeEvent(event)
