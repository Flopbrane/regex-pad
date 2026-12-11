# pylint: disable=E0611,C0301
"""現在の文書の見出しを表示し、元の編集位置へ移動するドック。"""

from __future__ import annotations

import re
from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextBlock, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dialogs.json_outline_panel import JsonOutlinePanel
from editor.edit_mode import EditMode
from editor.heading_outline import Heading, HierarchyMode, heading_depth, parse_headings
from editor.text_editor import TextEditor


class HeadingOutlineDock(QDockWidget):
    """章番号または見出しレベルで階層表示するナビゲーション。"""

    activated = Signal(object, int)
    toc_requested = Signal()
    trace_requested = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("heading-outline-dock")
        self.editor: TextEditor | None = None
        self.mode: EditMode = EditMode.TEXT
        self._block_count = 0
        self.suspend_refresh = False
        self._locations: dict[QTreeWidgetItem, tuple[QTextCursor, QTextCursor]] = {}
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        self.hierarchy = QComboBox(container)
        for key in ("auto", "level", "number"):
            self.hierarchy.addItem("", key)
        self.hierarchy.currentIndexChanged.connect(self.refresh)
        layout.addWidget(self.hierarchy)
        self.refresh_button = QPushButton(container)
        self.refresh_button.clicked.connect(self.refresh)
        layout.addWidget(self.refresh_button)
        self.toc_button = QPushButton(container)
        self.toc_button.clicked.connect(self.toc_requested.emit)
        layout.addWidget(self.toc_button)
        self.trace_button = QPushButton(container)
        self.trace_button.clicked.connect(self.trace_requested.emit)
        layout.addWidget(self.trace_button)
        self.tree = QTreeWidget(container)
        self.tree.setHeaderHidden(True)
        self.tree.itemActivated.connect(self._activate)
        self.tree.itemClicked.connect(self._activate)
        layout.addWidget(self.tree)
        self.json_panel = JsonOutlinePanel(container)
        self.json_panel.hide()
        layout.addWidget(self.json_panel)
        self.setWidget(container)

    def apply_language(self, text: Callable[[str], str]) -> None:
        """翻訳関数で表示名を更新する。"""
        self.setWindowTitle(text("heading_outline.title"))
        for index, key in enumerate(("auto", "level", "number")):
            self.hierarchy.setItemText(index, text(f"heading_outline.{key}"))
        self.refresh_button.setText(text("heading_outline.refresh"))
        self.toc_button.setText(text("toc.create"))
        self.trace_button.setText(text("trace.open"))
        self.json_panel.apply_language(text)
        if self.mode is EditMode.JSON:
            self.setWindowTitle(text("json.title"))

    def set_source(self, editor: TextEditor | None, mode: EditMode) -> None:
        """対象タブを切り替え、その文書だけを再解析する。"""
        if editor is self.editor and mode is self.mode:
            return
        self.editor, self.mode = editor, mode
        is_json = mode is EditMode.JSON
        for widget in (self.hierarchy, self.refresh_button, self.toc_button, self.trace_button, self.tree):
            widget.setVisible(not is_json)
        self.json_panel.setVisible(is_json)
        self.json_panel.set_source(editor if is_json else None)
        self.setWindowTitle(self.json_panel.text("json.title" if is_json else "heading_outline.title"))
        self.toc_button.setEnabled(editor is not None and mode in {EditMode.HTML, EditMode.WORDPRESS})
        self.trace_button.setEnabled(editor is not None and mode in {EditMode.HTML, EditMode.WORDPRESS})
        self.refresh()

    def refresh(self, _index: int = -1) -> None:
        """現在の本文から一覧を再構築する（本文と変更状態は触らない）。"""
        if self.mode is EditMode.JSON:
            self.json_panel.refresh()
            return
        self.tree.clear()
        self._locations.clear()
        editor: TextEditor | None = self.editor
        if editor is None:
            return
        document: QTextDocument = editor.document()
        self._block_count = document.blockCount()
        if self.mode not in {EditMode.MARKDOWN, EditMode.HTML, EditMode.WORDPRESS}:
            return
        headings: list[Heading] = parse_headings(editor.toPlainText(), self.mode)
        hierarchy_mode: HierarchyMode = self.hierarchy.currentData()
        base_level = min((heading.level for heading in headings), default=1)
        stack: list[tuple[int, QTreeWidgetItem]] = []
        for heading in headings:
            item: QTreeWidgetItem = self._add_heading(heading, stack, hierarchy_mode, base_level)
            first = QTextCursor(document.findBlockByNumber(heading.line_number - 1))
            last = QTextCursor(document.findBlockByNumber(heading.end_line_number - 1))
            self._locations[item] = first, last
        self.tree.expandAll()

    def _add_heading(
        self, heading: Heading, stack: list[tuple[int, QTreeWidgetItem]],
        mode: HierarchyMode, base_level: int,
    ) -> QTreeWidgetItem:
        depth: int = heading_depth(heading, mode, base_level=base_level)
        while stack and stack[-1][0] >= depth:
            stack.pop()
        parent: QTreeWidgetItem | QTreeWidget = stack[-1][1] if stack else self.tree
        item = QTreeWidgetItem(parent, [heading.title])
        item.setToolTip(0, f"H{heading.level} · {heading.line_number}")
        stack.append((depth, item))
        return item

    def document_changed(self, editor: TextEditor, position: int, removed: int, added: int) -> None:
        """見出しに関係する編集だけ一覧を更新し、通常の入力は再解析しない。"""
        if self.suspend_refresh or editor is not self.editor or not self.isVisible():
            return
        if self.mode is EditMode.JSON:
            return
        document: QTextDocument = editor.document()
        if document.blockCount() != self._block_count or removed > 1 or added > 1:
            self.refresh()
            return
        block: QTextBlock = document.findBlock(position)
        if not block.isValid():
            self.refresh()
            return
        if re.search(
            r"^ {0,3}#{1,6}(?:\s|$)|<\s*/?h[1-6]\b|<!--|-->|<\s*/?(?:script|style)\b",
            block.text(), re.IGNORECASE,
        ):
            self.refresh()
            return
        if any(first.blockNumber() <= block.blockNumber() <= last.blockNumber()
               for first, last in self._locations.values()):
            self.refresh()

    def _activate(self, item: QTreeWidgetItem, _column: int) -> None:
        """一覧に保持したカーソルの現在位置を通知する。"""
        location: tuple[QTextCursor, QTextCursor] | None = self._locations.get(item)
        if self.editor is not None and location is not None:
            self.activated.emit(self.editor, location[0].position())
