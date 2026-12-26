"""Persistent background markers for editor documents."""
from __future__ import annotations

import base64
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
        self._sidecar_path: Path | None = None
        self._source_identity: tuple[int, int] | None = None
        self._source_digest: str | None = None
        self._recovered = False
        self._invalid_recovery: dict[str, object] | None = None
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

    def copy_to(self, target: ScriptMarkers) -> None:
        """Transfer live marker state without sharing document cursors."""
        if self.editor.toPlainText() != target.editor.toPlainText():
            raise ValueError("Marker transfer requires identical document text")
        target.ranges = []
        for original, color in self.ranges:
            cursor = QTextCursor(target.editor.document())
            cursor.setPosition(original.selectionStart())
            cursor.setPosition(original.selectionEnd(), QTextCursor.MoveMode.KeepAnchor)
            target.ranges.append((cursor, color))
        target.path = self.path
        target.blocked = self.blocked
        target.dirty = self.dirty
        target._sidecar_data = self._sidecar_data
        target._sidecar_path = self._sidecar_path
        target._source_identity = self._source_identity
        target._source_digest = self._source_digest
        target._recovered = self._recovered
        target._invalid_recovery = self._invalid_recovery
        target._history = {key: list(ranges) for key, ranges in self._history.items()}
        target.editor._apply_extra_selections()

    def recovery_state(self, source_path: Path | None = None) -> dict[str, object]:
        """Serialize a snapshot with its original optimistic-write evidence."""
        if self._invalid_recovery is not None:
            return self._invalid_recovery
        path = source_path if source_path is not None else self.path
        rebound = source_path is not None and self.path is not None and source_path != self.path
        sidecar_path = self.sidecar(source_path) if source_path is not None and rebound else self._sidecar_path
        return {
            "version": 1, "text_sha256": _digest(self.editor.toPlainText()),
            "ranges": [[c.selectionStart(), c.selectionEnd(), color] for c, color in self.ranges],
            "path": str(path) if path is not None else None,
            "sidecar_path": str(sidecar_path) if sidecar_path is not None else None,
            "sidecar_data": None if rebound else base64.b64encode(self._sidecar_data).decode("ascii") if self._sidecar_data is not None else None,
            "source_identity": list(self._source_identity) if self._source_identity is not None else None,
            "source_digest": self._source_digest,
            "blocked": self.blocked or rebound, "dirty": self.dirty,
        }

    def restore_recovery(self, state: dict[str, object], path: Path | None) -> str | None:
        """Restore into memory only; reject malformed or unrelated snapshots."""
        try:
            if (state.get("version") != 1 or state.get("text_sha256") != _digest(self.editor.toPlainText())
                    or state.get("path") != (str(path) if path is not None else None)
                    or type(state.get("blocked")) is not bool or type(state.get("dirty")) is not bool):
                raise ValueError("復旧マーカーの対象または形式が一致しません。")
            raw_ranges = state.get("ranges")
            if not isinstance(raw_ranges, list):
                raise TypeError("復旧マーカーの範囲が不正です。")
            boundaries = {0}
            offset = 0
            for character in self.editor.toPlainText():
                offset += 2 if ord(character) > 0xffff else 1
                boundaries.add(offset)
            ranges = []
            for item in raw_ranges:
                if (not isinstance(item, list) or len(item) != 3
                        or type(item[0]) is not int or type(item[1]) is not int
                        or item[0] not in boundaries or item[1] not in boundaries
                        or item[0] > item[1] or not isinstance(item[2], str) or item[2] not in COLORS):
                    raise ValueError("復旧マーカーの位置または色が不正です。")
                cursor = QTextCursor(self.editor.document())
                cursor.setPosition(item[0])
                cursor.setPosition(item[1], QTextCursor.MoveMode.KeepAnchor)
                ranges.append((cursor, item[2]))
            raw_sidecar = state.get("sidecar_path")
            sidecar_path = Path(raw_sidecar) if isinstance(raw_sidecar, str) else None
            if raw_sidecar is not None and (sidecar_path is None or path is None
                    or sidecar_path.parent != path.parent or not sidecar_path.name.endswith(".marker.json")):
                raise ValueError("復旧マーカーJSONの保存先が不正です。")
            raw_bytes = state.get("sidecar_data")
            if raw_bytes is not None and not isinstance(raw_bytes, str):
                raise ValueError("復旧マーカーJSONの保存内容が不正です。")
            sidecar_data = base64.b64decode(raw_bytes, validate=True) if isinstance(raw_bytes, str) else None
            identity = state.get("source_identity")
            if identity is not None and (not isinstance(identity, list) or len(identity) != 2
                    or any(type(n) is not int or n < 0 for n in identity)):
                raise ValueError("復旧ファイルの識別情報が不正です。")
            digest = state.get("source_digest")
            if digest is not None and (not isinstance(digest, str) or len(digest) != 64
                                       or any(c not in "0123456789abcdef" for c in digest)):
                raise ValueError("復旧ファイルの照合情報が不正です。")
        except (ValueError, TypeError, OSError) as error:
            self.path = path
            self.blocked = self.dirty = True
            self._invalid_recovery = state
            return str(error)
        self.path = path
        self._sidecar_path = sidecar_path
        self._sidecar_data = sidecar_data
        self._source_identity = tuple(identity) if isinstance(identity, list) else None
        self._source_digest = digest if isinstance(digest, str) else None
        self._recovered = True
        self.ranges = ranges
        self.blocked = bool(state["blocked"])
        self.dirty = bool(state["dirty"])
        self._history.clear()
        self._snapshot()
        self.editor._apply_extra_selections()
        return None

    def check_save_target(self, path: Path) -> None:
        """Check recovery and sidecar conflicts before replacing source text."""
        same_source = path == self.path or (self.path is not None and not self.path.exists()
                                           and self.file_identity(path) == self._source_identity)
        if self.blocked and same_source:
            raise ValueError("マーカー情報の確認・修復が必要です。元のファイルは上書きしません。")
        if self._recovered and same_source:
            current = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            if current != self._source_digest:
                raise FileExistsError("復旧後に元の本文が変化しています。名前を付けて保存してください。")
        sidecar = self.sidecar(path)
        expected = self._sidecar_data if same_source and self._sidecar_path == sidecar else None
        current_bytes = sidecar.read_bytes() if sidecar.exists() else None
        paired_move = same_source and self._sidecar_path is not None and not self._sidecar_path.exists()
        if current_bytes != expected and not (paired_move and current_bytes == self._sidecar_data):
            raise FileExistsError("保存先のマーカーJSONが変更されています。上書きしません。")
        if (same_source and self._sidecar_path is not None and self._sidecar_path != sidecar
                and self._sidecar_path.exists() and self._sidecar_path.read_bytes() != self._sidecar_data):
            raise FileExistsError("改名前のマーカーJSONが変更されています。上書きしません。")

    @staticmethod
    def file_identity(path: Path) -> tuple[int, int] | None:
        """Use filesystem identity, never text alone, to recognize a rename."""
        if path.is_symlink() or not path.is_file():
            return None
        stat = path.stat()
        return (stat.st_dev, stat.st_ino) if stat.st_ino else None

    def _remember_source(self, path: Path) -> None:
        self._source_identity = self.file_identity(path)
        self._source_digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None

    def resolve_source_path(self, path: Path) -> Path:
        """Find a uniquely renamed, unchanged source in its original folder."""
        if path != self.path:
            return path
        if path.exists():
            if self._source_identity is not None and self.file_identity(path) != self._source_identity:
                raise FileExistsError("元の名前のファイルが置き換わっています。名前を付けて保存してください。")
            return path
        matches = [candidate for candidate in path.parent.iterdir()
                   if self._source_identity is not None and self.file_identity(candidate) == self._source_identity]
        if len(matches) != 1 or hashlib.sha256(matches[0].read_bytes()).hexdigest() != self._source_digest:
            raise FileNotFoundError("元のファイルを安全に特定できません。名前を付けて保存してください。")
        return matches[0]

    def _find_sidecar(self, path: Path) -> Path:
        adjacent = self.sidecar(path)
        if adjacent.exists() or self._source_identity is None:
            return adjacent
        candidates = []
        unverified = False
        for candidate in path.parent.glob("*.marker.json"):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                name = data.get("source_file")
                if (isinstance(name, str) and Path(name).name == name
                        and candidate == self.sidecar(path.with_name(name))
                        and not path.with_name(name).exists()):
                    if data.get("source_identity") == list(self._source_identity):
                        candidates.append(candidate)
                    elif data.get("text_sha256") == _digest(self.editor.toPlainText()):
                        unverified = True
            except (OSError, UnicodeError, ValueError, AttributeError):
                continue
        if len(candidates) > 1:
            raise ValueError("改名前のマーカーJSONが複数あるため自動追従できません。")
        if not candidates and unverified:
            raise ValueError("本文が一致する旧名のJSONがありますが識別情報を確認できません。旧JSONを保持し、コピーしたJSONでマーカー修復を行ってください。")
        return candidates[0] if candidates else adjacent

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
        self._recovered = False
        self._invalid_recovery = None
        self._sidecar_path = self.sidecar(path)
        try:
            self._remember_source(path)
            sidecar = self._find_sidecar(path)
            self._sidecar_path = sidecar
            if not sidecar.exists():
                self.editor._apply_extra_selections()
                return None
            data = sidecar.read_bytes()
            obj = json.loads(data.decode("utf-8"))
            renamed = (self._source_identity is not None
                       and obj.get("source_identity") == list(self._source_identity)
                       and isinstance(obj.get("source_file"), str)
                       and Path(obj["source_file"]).name == obj["source_file"]
                       and not path.with_name(obj["source_file"]).exists())
            if obj.get("version") != 1 or (obj.get("source_file") != path.name and not renamed) or obj.get("text_sha256") != _digest(self.editor.toPlainText()):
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
            self.dirty = obj.get("source_file") != path.name or sidecar != self.sidecar(path)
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
        origin = self._sidecar_path
        paired_move = (origin is not None and origin != sidecar and not origin.exists()
                       and self._sidecar_data is not None and current_data == self._sidecar_data)
        migrating = origin is not None and origin != sidecar and (path == self.path or not self.path or not self.path.exists())
        if paired_move:
            migrating = False
        if migrating and origin is not None and (origin.read_bytes() if origin.exists() else None) != self._sidecar_data:
            raise FileExistsError("改名前のマーカーJSONが変更されたため保存できません。")
        expected_data = self._sidecar_data if (path == self.path and not migrating) or paired_move else None
        if current_data != expected_data:
            raise FileExistsError(f"マーカーファイルが作成または変更されたため保存できません: {sidecar}")
        if not self.ranges:
            # Never remove a sidecar belonging to a different save-as target.
            if self.dirty and path == self.path and sidecar.exists():
                sidecar.unlink()
            self._sidecar_data = None
            self.path = path
            self._sidecar_path = sidecar
            self._remember_source(path)
            self.dirty = False
            self.blocked = False
            self._recovered = False
            self._invalid_recovery = None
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
            self._sidecar_path = sidecar
            self._remember_source(path)
            self.dirty = False
            self.blocked = False
            self._recovered = False
            self._invalid_recovery = None
            return
        payload = {"version": 1, "source_file": path.name, "position_units": "1-based UTF-16; end exclusive",
                   "text_sha256": _digest(self.editor.toPlainText()), "markers": markers}
        identity = self.file_identity(path)
        if identity is not None:
            payload["source_identity"] = list(identity)
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        temp_name = ""
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=sidecar.parent, delete=False) as stream:
                temp_name = stream.name
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            if migrating:
                # Publish without replacing a concurrently created destination.
                # Keep the old JSON as recovery evidence.
                os.link(temp_name, sidecar)
            else:
                os.replace(temp_name, sidecar)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)
        self._sidecar_data = sidecar.read_bytes()
        self.path = path
        self._sidecar_path = sidecar
        self._remember_source(path)
        self.blocked = False
        self.dirty = False
        self._recovered = False
        self._invalid_recovery = None
