"""Persistent background markers for editor documents."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtGui import QTextCursor

if TYPE_CHECKING:
    from editor.text_editor import TextEditor

COLORS = {"yellow": "#fff29b", "green": "#c8f5c2", "blue": "#c9e6ff", "pink": "#ffd0e3", "orange": "#ffddb0"}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ScriptMarkers:
    """Track ranges with Qt cursors and persist only against saved text."""

    def __init__(self, editor: TextEditor) -> None:
        self.editor = editor
        self.ranges: list[tuple[QTextCursor, str]] = []
        self.path: Path | None = None
        self.blocked = False
        self.dirty = False
        self._sidecar_data: bytes | None = None
        self._history: dict[str, list[tuple[int, int, str]]] = {}
        editor.document().contentsChange.connect(self._changed)
        editor.textChanged.connect(self._text_changed)

    def _snapshot(self) -> None:
        self._history[_digest(self.editor.toPlainText())] = [
            (cursor.selectionStart(), cursor.selectionEnd(), color)
            for cursor, color in self.ranges
        ]
        if len(self._history) > 200:
            self._history.pop(next(iter(self._history)))

    def _text_changed(self) -> None:
        if not self.ranges and not self._history:
            return
        key = _digest(self.editor.toPlainText())
        if key in self._history:
            restored: list[tuple[QTextCursor, str]] = []
            for start, end, color in self._history[key]:
                cursor = QTextCursor(self.editor.document())
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                restored.append((cursor, color))
            self.ranges = restored
            self.editor._apply_extra_selections()
        else:
            self._snapshot()

    @staticmethod
    def sidecar(path: Path) -> Path:
        return path.with_name(path.name + ".marker.json")

    def _changed(self, _position: int, _removed: int, _added: int) -> None:
        if self.ranges:
            self.dirty = True
            self.editor._apply_extra_selections()

    def add(self, start: int, end: int, color: str) -> None:
        if start >= end or color not in COLORS:
            return
        # Replace overlapping markers; adjacent markers stay independent.
        self.ranges = [(cursor, shade) for cursor, shade in self.ranges
                       if cursor.selectionEnd() <= start or cursor.selectionStart() >= end]
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.ranges.append((cursor, color))
        self._snapshot()
        self.dirty = True
        self.editor._apply_extra_selections()

    def remove_at(self, position: int) -> bool:
        for index, (cursor, _) in enumerate(self.ranges):
            if cursor.selectionStart() <= position < cursor.selectionEnd():
                self.ranges.pop(index)
                self._snapshot()
                self.dirty = True
                self.editor._apply_extra_selections()
                return True
        return False

    def contains(self, position: int) -> bool:
        return any(c.selectionStart() <= position < c.selectionEnd() for c, _ in self.ranges)

    def load(self, path: Path) -> str | None:
        self.path = path
        self.ranges = []
        self._history.clear()
        self.blocked = False
        self.dirty = False
        self._sidecar_data = None
        sidecar = self.sidecar(path)
        if not sidecar.exists():
            self.editor._apply_extra_selections()
            return None
        try:
            data = sidecar.read_bytes()
            obj = json.loads(data.decode("utf-8"))
            if obj.get("version") != 1 or obj.get("source_file") != path.name or obj.get("text_sha256") != _digest(self.editor.toPlainText()):
                raise ValueError("本文が変更されているか、JSONの対象が一致しません")
            doc = self.editor.document()
            ranges: list[tuple[QTextCursor, str]] = []
            for item in obj["markers"]:
                a = doc.findBlockByNumber(item["start_line"] - 1)
                b = doc.findBlockByNumber(item["end_line"] - 1)
                ac, bc = item["start_column"] - 1, item["end_column"] - 1
                if not a.isValid() or not b.isValid() or not (0 <= ac < a.length()) or not (0 <= bc < b.length()) or item["color"] not in COLORS:
                    raise ValueError("マーカーの位置または色が不正です")
                start, end = a.position() + ac, b.position() + bc
                if start >= end:
                    raise ValueError("マーカーの範囲が不正です")
                cursor = QTextCursor(doc)
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                ranges.append((cursor, item["color"]))
            self.ranges = ranges
            self._sidecar_data = data
        except (OSError, UnicodeError, ValueError, TypeError, KeyError, AttributeError) as error:
            self.blocked = True
            self.editor._apply_extra_selections()
            return str(error)
        self._snapshot()
        self.editor._apply_extra_selections()
        return None

    def save(self, path: Path) -> None:
        if self.blocked and path == self.path:
            raise ValueError("既存マーカー情報の確認が必要なため上書きできません")
        sidecar = self.sidecar(path)
        current_data = sidecar.read_bytes() if sidecar.exists() else None
        expected_data = self._sidecar_data if path == self.path else None
        if current_data != expected_data:
            raise FileExistsError(f"マーカーファイルが作成または変更されたため保存できません: {sidecar}")
        if not self.ranges:
            # Never remove a sidecar belonging to a different save-as target.
            if self.dirty and path == self.path and sidecar.exists():
                sidecar.unlink()
            self._sidecar_data = None
            self.path = path
            self.dirty = False
            return
        doc = self.editor.document()
        markers = []
        for cursor, color in self.ranges:
            start, end = cursor.selectionStart(), cursor.selectionEnd()
            if start == end:
                continue
            a, b = doc.findBlock(start), doc.findBlock(end)
            markers.append({"start_line": a.blockNumber() + 1, "start_column": start - a.position() + 1,
                            "end_line": b.blockNumber() + 1, "end_column": end - b.position() + 1,
                            "color": color, "text": cursor.selection().toPlainText()})
        if not markers:
            if self.dirty and path == self.path and sidecar.exists():
                sidecar.unlink()
            self.ranges = []
            self._sidecar_data = None
            self.path = path
            self.dirty = False
            return
        payload = {"version": 1, "source_file": path.name, "position_units": "1-based UTF-16; end exclusive",
                   "text_sha256": _digest(self.editor.toPlainText()), "markers": markers}
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        temp_name = ""
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=sidecar.parent, delete=False) as stream:
                temp_name = stream.name
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(temp_name, sidecar)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)
        self._sidecar_data = sidecar.read_bytes()
        self.path = path
        self.blocked = False
        self.dirty = False
