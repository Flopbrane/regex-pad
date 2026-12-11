"""JSON navigation and explicit range edits in the main editor's left dock."""

from __future__ import annotations

import json
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from editor.json_structure import (
    JsonNode,
    JsonStructure,
    format_json,
    parse_json_structure,
)
from editor.syntax_colors import syntax_palette
from editor.text_editor import TextEditor


class JsonOutlinePanel(QWidget):
    """Keep raw text authoritative and reject stale tree edits."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.editor: TextEditor | None = None
        self.source = ""
        self.structure: JsonStructure | None = None
        self.nodes: dict[QTreeWidgetItem, JsonNode] = {}
        self.revision = -1
        self.error_position = 0
        self.text: Callable[..., str] = lambda key, **kwargs: key
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.error_button = QPushButton()
        self.error_button.clicked.connect(self.jump_error)
        layout.addWidget(self.error_button)
        self.path = QLabel("$")
        self.path.setWordWrap(True)
        self.path.setTextFormat(Qt.TextFormat.PlainText)
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.path)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.currentItemChanged.connect(self._selected)
        self.tree.itemClicked.connect(lambda item, column: self.jump_selected())
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        layout.addWidget(self.tree, 2)
        self.value_edit = QPlainTextEdit()
        layout.addWidget(self.value_edit, 1)
        row = QHBoxLayout()
        self.apply_button = QPushButton()
        self.cancel_button = QPushButton()
        self.apply_button.clicked.connect(self.apply_value)
        self.cancel_button.clicked.connect(lambda: self._selected(self.tree.currentItem(), None))
        row.addWidget(self.apply_button)
        row.addWidget(self.cancel_button)
        layout.addLayout(row)

    def apply_language(self, text: Callable[..., str]) -> None:
        self.text = text
        self.tree.setHeaderLabels([text("json.key"), text("json.type"), text("json.value")])
        self.error_button.setText(text("json.jump_error"))
        self.apply_button.setText(text("json.apply"))
        self.cancel_button.setText(text("json.cancel"))
        if self.editor is not None:
            self.refresh()

    def set_source(self, editor: TextEditor | None) -> None:
        if editor is self.editor:
            return
        if self.editor is not None:
            self.editor.textChanged.disconnect(self._source_changed)
        self.editor = editor
        if editor is not None:
            editor.textChanged.connect(self._source_changed)
        self.refresh(False)

    def _source_changed(self) -> None:
        """Large documents refresh only on explicit validation, avoiding edit stalls."""
        if self.editor is not None and self.editor.toPlainText() == self.source:
            # Qt also emits textChanged for display formatting/font changes.
            self.revision = self.editor.document().revision()
            return
        if self.editor is not None and self.editor.document().characterCount() > 100_000:
            self.structure = None
            self.tree.clear()
            self.nodes.clear()
            self.path.setText("$")
            self.value_edit.clear()
            self.value_edit.setEnabled(False)
            self.apply_button.setEnabled(False)
            self.error_button.hide()
            self.status.setText(self.text("json.manual_update"))
            return
        self.refresh(False)

    def refresh(self, preserve_selection: bool = True) -> None:
        """Parse once per text change, never on caret movement or a timer."""
        previous = self.path.text() if preserve_selection else ""
        expanded = {node.path for item, node in self.nodes.items() if item.isExpanded()}
        self.tree.clear()
        self.nodes.clear()
        self.structure = None
        self.apply_button.setEnabled(False)
        self.value_edit.setEnabled(False)
        self.value_edit.clear()
        self.path.setText("$")
        self.error_button.hide()
        if self.editor is None:
            self.status.clear()
            return
        self.source = self.editor.toPlainText()
        self.revision = self.editor.document().revision()
        try:
            self.structure = parse_json_structure(self.source)
        except json.JSONDecodeError as error:
            self.error_position = error.pos
            messages = {
                "Expecting ',' delimiter": "json.expected_comma",
                "Expecting ':' delimiter": "json.expected_colon",
                "Expecting property name enclosed in double quotes": "json.expected_key",
                "Expecting value": "json.expected_value",
                "Extra data": "json.extra_data",
            }
            detail = self.text(messages[error.msg]) if error.msg in messages else error.msg
            self.status.setText(self.text("json.error", line=error.lineno, column=error.colno, detail=detail))
            self.error_button.show()
            return
        except (ValueError, RecursionError) as error:
            self.status.setText(self.text("json.limit", detail=str(error)))
            return
        self.status.setText(self.text("json.duplicate" if self.structure.duplicates else "json.valid"))

        def add(node: JsonNode, parent: QTreeWidget | QTreeWidgetItem) -> None:
            raw = self.source[node.start:node.end]
            preview = f"{len(node.children)}" if node.kind in {"object", "array"} else raw[:100]
            item = QTreeWidgetItem(parent, [node.label, node.kind, preview])
            item.setToolTip(0, node.path)
            self.nodes[item] = node
            for child in node.children:
                add(child, item)
            item.setExpanded(node.path == "$" or node.path in expanded)
            if node.path == previous:
                self.tree.setCurrentItem(item)

        add(self.structure.root, self.tree)
        self.refresh_colors()
        self.tree.resizeColumnToContents(0)

    def refresh_colors(self) -> None:
        """Recolor the tree without reparsing or altering its selection or draft."""
        profile = self.editor.syntax_profiles.get("json", "standard") if self.editor is not None else "standard"
        colors = syntax_palette(profile, self.tree.palette().base().color().name())
        for item, node in self.nodes.items():
            role = {"boolean": "literal", "null": "literal", "object": "punctuation", "array": "punctuation"}.get(node.kind, node.kind)
            item.setForeground(0, QBrush() if profile == "off" else QBrush(QColor(colors["key"])))
            for column in (1, 2):
                item.setForeground(column, QBrush() if profile == "off" else QBrush(QColor(colors[role])))

    def _selected(self, item: QTreeWidgetItem | None, _old: QTreeWidgetItem | None) -> None:
        node = self.nodes.get(item) if item is not None else None
        editable = node is not None and self.structure is not None and not self.structure.duplicates
        self.apply_button.setEnabled(editable)
        self.value_edit.setEnabled(editable)
        if node is None:
            return
        self.path.setText(node.path)
        raw = self.source[node.start:node.end]
        self.value_edit.setPlainText(json.loads(raw) if node.kind == "string" else raw)

    def _current(self) -> JsonNode | None:
        item = self.tree.currentItem()
        return self.nodes.get(item) if item is not None else None

    def _fresh(self) -> bool:
        return (self.editor is not None and self.structure is not None
                and self.editor.document().revision() == self.revision
                and self.editor.toPlainText() == self.source)

    def _replace(self, start: int, end: int, replacement: str) -> None:
        editor = self.editor
        if editor is None or not self._fresh():
            return
        cursor = editor.textCursor()
        cursor.setPosition(editor.text_position_to_cursor_position(start))
        cursor.setPosition(editor.text_position_to_cursor_position(end), QTextCursor.MoveMode.KeepAnchor)
        cursor.beginEditBlock()
        cursor.insertText(replacement)
        cursor.endEditBlock()
        editor.setTextCursor(cursor)

    def apply_value(self) -> None:
        node = self._current()
        if node is None or not self._fresh() or self.structure is None or self.structure.duplicates:
            return
        value = self.value_edit.toPlainText()
        replacement = json.dumps(value, ensure_ascii=False) if node.kind == "string" else value
        try:
            parsed = parse_json_structure(replacement)
            if parsed.root.kind != node.kind or parsed.duplicates:
                raise ValueError(self.text("json.same_type"))
        except (ValueError, RecursionError) as error:
            self.status.setText(self.text("json.value_error", detail=str(error)))
            return
        self._replace(node.start, node.end, replacement)

    def format_document(self) -> None:
        if not self._fresh() or self.structure is None or self.structure.duplicates:
            return
        self._replace(0, len(self.source), format_json(self.source, self.structure.root))

    def _jump(self, start: int, end: int) -> None:
        editor = self.editor
        if editor is None:
            return
        cursor = editor.textCursor()
        cursor.setPosition(editor.text_position_to_cursor_position(start))
        cursor.setPosition(editor.text_position_to_cursor_position(end), QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        editor.centerCursor()
        editor.setFocus()

    def jump_selected(self) -> None:
        node = self._current()
        if node is not None and self._fresh():
            self._jump(node.start, node.end)

    def jump_error(self) -> None:
        self._jump(self.error_position, self.error_position)

    def locate_cursor(self) -> None:
        if not self._fresh() or self.editor is None:
            return
        position = self.editor.cursor_position_to_text_position(self.editor.textCursor().position())
        matches = [(item, node) for item, node in self.nodes.items() if node.start <= position <= node.end]
        if matches:
            item, _ = min(matches, key=lambda pair: pair[1].end - pair[1].start)
            parent = item.parent()
            while parent is not None:
                parent.setExpanded(True)
                parent = parent.parent()
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    def copy_part(self, part: str) -> None:
        node = self._current()
        if node is None or not self._fresh():
            return
        value = {"path": node.path, "key": node.label, "value": self.source[node.start:node.end]}[part]
        QApplication.clipboard().setText(value)

    def add_actions(self, menu: QMenu) -> None:
        for key, callback in (
            ("validate", self.refresh), ("locate", self.locate_cursor),
            ("jump", self.jump_selected), ("copy_path", lambda: self.copy_part("path")),
            ("format", self.format_document),
        ):
            action = menu.addAction(self.text("json." + key))
            action.triggered.connect(callback)
            if key != "validate":
                action.setEnabled(self.structure is not None)

    def _tree_menu(self, position: object) -> None:
        # The signal supplies a QPoint; select the actual right-click target.
        from PySide6.QtCore import QPoint
        if not isinstance(position, QPoint):
            return
        item = self.tree.itemAt(position)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        menu = QMenu(self)
        self.add_actions(menu)
        for part in ("key", "value"):
            menu.addAction(self.text("json.copy_" + part)).triggered.connect(lambda checked=False, part=part: self.copy_part(part))
        menu.addAction(self.text("json.expand")).triggered.connect(self.tree.expandAll)
        menu.addAction(self.text("json.collapse")).triggered.connect(self.tree.collapseAll)
        menu.exec(self.tree.viewport().mapToGlobal(position))
