# pylint: disable=E0611,C0301,C0103
"""選択した見出しのソース編集と簡易描画を同期するウインドウ。"""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from collections.abc import Callable
from html import unescape
from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QTextBlock, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextDocumentLayout,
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
from editor.trace_preview import marked_html
from search.incremental_markers import IndexedSource

if TYPE_CHECKING:
    from main import MainWindow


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
        self._element_positions: list[int] = []
        self._unavailable_positions: set[int] = set()
        self._position_map = IndexedSource("")
        self._swatches_initially_enabled = editor.html_highlighter.inline_color_enabled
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
        self.code = TextEditor()
        # One document has one syntax highlighter. Reuse its block data for swatches.
        self.code.html_highlighter.setDocument(None)
        self.code.html_highlighter.deleteLater()
        self.code.setDocument(editor.document())
        self.code.html_highlighter = editor.html_highlighter
        editor.set_edit_mode(mode, True)
        self.code.setFont(editor.font())
        self.code.set_line_numbers_enabled(editor.line_numbers_enabled)
        self.code.set_word_wrap_enabled(editor.word_wrap_enabled)
        self.code.set_editor_colors(
            background_color=editor.editor_background_color,
            text_color=editor.editor_text_color,
            html_tag_color=editor.html_tag_color,
            wordpress_core_block_color=editor.wordpress_core_block_color,
        )
        self.code.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.code.customContextMenuRequested.connect(self._show_code_context_menu)
        self.code.inline_color_clicked.connect(self._choose_inline_color)
        code_layout.addWidget(self.code)
        split.addWidget(code_box)
        preview_box = QWidget(split)
        preview_layout = QVBoxLayout(preview_box)
        preview_layout.addWidget(QLabel(text("trace.preview"), preview_box))
        self.preview = QTextBrowser(preview_box)
        self.preview.setOpenExternalLinks(False)
        self.preview.viewport().installEventFilter(self)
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
        self.code.verticalScrollBar().valueChanged.connect(self._sync_preview_scroll)
        editor.document().contentsChange.connect(self._source_changed)
        editor.destroyed.connect(self.close)

    def eventFilter(self, watched, event):
        if hasattr(self, "preview") and watched is self.preview.viewport() and event.type() == QEvent.Type.Resize:
            self._unavailable_positions.clear()
        return super().eventFilter(watched, event)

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
            self._update_preview()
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
        self._sync_preview_scroll()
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
        source: str = self.editor.toPlainText()
        self._position_map = IndexedSource(source)
        rendered, self._element_positions = marked_html(source)
        self._unavailable_positions.clear()
        previous_scroll = self.preview.verticalScrollBar().value()
        self.preview.setHtml("<html><body>" + rendered + "</body></html>")
        if not self._sync_preview_scroll():
            bar = self.preview.verticalScrollBar()
            bar.setValue(min(previous_scroll, bar.maximum()))

    def _sync_preview_scroll(self, _value: int = 0) -> bool:
        """Align the preview with the top source element (not the selected heading)."""
        block: QTextBlock = self.code.firstVisibleBlock()
        if not block.isValid():
            return False
        source_position: int = self._position_map.python_position(block.position())
        index = bisect_right(self._element_positions, source_position) - 1
        if index < 0 and self._element_positions:
            index = 0
        bar = self.preview.verticalScrollBar()
        previous_scroll = bar.value()
        if bar.maximum() == 0:
            return True
        # Qt can map an empty/invisible HTML element's anchor to y=0. Try the
        # nearest earlier rendered element rather than jumping to the beginning.
        for candidate in reversed(self._element_positions[max(0, index - 24):index + 1]):
            if candidate in self._unavailable_positions:
                continue
            self.preview.scrollToAnchor(f"trace-source-{candidate}")
            if bar.value() or block.blockNumber() < 25:
                return True
            self._unavailable_positions.add(candidate)
        bar.setValue(min(previous_scroll, bar.maximum()))
        return False

    def _show_code_context_menu(self, position) -> None:
        """Use the main editor's insertion actions on its shared document."""
        host: MainWindow = cast("MainWindow", self.parent())
        if host is None:
            return
        source_cursor: QTextCursor = self.code.textCursor()
        if not source_cursor.hasSelection():
            source_cursor = self.code.cursorForPosition(position)
            self.code.setTextCursor(source_cursor)
        self.editor.setTextCursor(source_cursor)
        create_context_menu = getattr(host, "_create_editor_context_menu", None)
        if not callable(create_context_menu):
            return

        menu: QMenu = cast(QMenu, create_context_menu())
        menu.exec(self.code.mapToGlobal(position))
        self.code.setTextCursor(self.editor.textCursor())
        self.code.setFocus()

    def _choose_inline_color(self, start: int, color: str) -> None:
        host: MainWindow = cast("MainWindow", self.parent())
        if host is not None:
            host._choose_inline_color(self.editor, start, color)  # pylint: disable=protected-access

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
        self.editor.set_edit_mode(self.mode, self._swatches_initially_enabled)
        super().closeEvent(event)
