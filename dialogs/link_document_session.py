"""Bind link dialogs to one editor, document and text revision."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtGui import QTextCursor

from editor.text_editor import TextEditor
from links.html_links import LinkEditError, LinkPlan


class LinkDocumentSession:
    def __init__(self, editor: TextEditor, is_current: Callable[[], bool]) -> None:
        self.editor = editor
        self.is_current = is_current
        self.document = editor.document()
        self.source = editor.toPlainText()
        self.revision = self.document.revision()

    def validate(self) -> None:
        try:
            valid = (self.is_current() and self.editor.document() is self.document
                     and self.document.revision() == self.revision
                     and self.editor.toPlainText() == self.source)
        except RuntimeError:
            valid = False
        if not valid:
            raise LinkEditError("stale_target")

    def apply(self, plan: LinkPlan) -> None:
        self.validate()
        if self.editor.isReadOnly():
            raise LinkEditError("read_only")
        if plan.source != self.source:
            raise LinkEditError("stale_target")
        edits = sorted(plan.edits, key=lambda item: item.start)
        previous_end = 0
        for edit in edits:
            if not previous_end <= edit.start <= edit.end <= len(self.source):
                raise LinkEditError("invalid_range")
            previous_end = edit.end
        if not edits:
            return
        boundaries = {offset for edit in edits for offset in (edit.start, edit.end)}
        positions: dict[int, int] = {}
        units = 0
        for index, char in enumerate(self.source):
            if index in boundaries:
                positions[index] = units
            units += 2 if ord(char) > 0xFFFF else 1
        positions[len(self.source)] = units
        cursor = QTextCursor(self.document)
        cursor.beginEditBlock()
        try:
            for edit in reversed(edits):
                cursor.setPosition(positions[edit.start])
                cursor.setPosition(positions[edit.end], QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(edit.replacement)
        finally:
            cursor.endEditBlock()

    def jump(self, position: int) -> None:
        self.validate()
        cursor = self.editor.textCursor()
        cursor.setPosition(self.editor.text_position_to_cursor_position(position))
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
