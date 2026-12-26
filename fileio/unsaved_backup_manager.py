"""未保存の文書を復元するためのバックアップを管理する。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QLockFile

from app_logging import LogLevel, get_logger


@dataclass(frozen=True)
class UnsavedBackup:
    """未保存の文書1件と復元に必要な情報を保持する。"""
    text: str
    encoding: str
    save_file_path: Path | None = None
    marker_state: dict[str, Any] | None = None
    text_modified: bool = True


@dataclass(frozen=True)
class UnsavedBackupSession:
    """複数の未保存文書を復元可能なセッションとしてまとめる。"""
    tabs: list[UnsavedBackup]
    current_index: int = 0


class UnsavedBackupManager:
    """復元用データと履歴スナップショットを読み書きする。"""
    HISTORY_RETENTION_COUNT = 10

    def __init__(self, backup_path: Path, *, owner_id: str | None = None) -> None:
        """復元用データと履歴の保存先を設定する。"""
        self.backup_path = backup_path
        self.owner_id = owner_id
        self.journal_path = backup_path.parent / "sessions" / f"session-{owner_id}.json" if owner_id is not None else None
        self._lease: QLockFile | None = None
        self._recovered_sources: list[tuple[Path, bytes]] = []

    def _acquire_journal(self) -> bool:
        if self.journal_path is None:
            return True
        if self._lease is not None:
            return self._lease.isLocked()
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        self._lease = QLockFile(str(self.journal_path) + ".lock")
        self._lease.setStaleLockTime(0)
        return self._lease.tryLock(0)

    def load_recovery_session(self) -> UnsavedBackupSession | None:
        """Combine abandoned window journals, excluding currently live owners."""
        sessions = []
        self._recovered_sources = []
        folder = self.backup_path.parent / "sessions"
        for path in sorted(folder.glob("session-*.json")) if folder.exists() else []:
            if path == self.journal_path or path.is_symlink() or not path.is_file():
                continue
            lease = QLockFile(str(path) + ".lock")
            lease.setStaleLockTime(0)
            if not lease.tryLock(0):
                continue
            try:
                data = path.read_bytes()
                session = self.load_session_from_path(path)
                if session is not None:
                    sessions.append(session)
                    self._recovered_sources.append((path, data))
            except OSError:
                continue
            finally:
                lease.unlock()
        # The compatibility file duplicates one journal. Do not restore a live
        # window's compatibility copy, or add the same snapshot twice.
        try:
            legacy_data = json.loads(self.backup_path.read_text(encoding="utf-8"))
            owner = legacy_data.get("recovery_owner") if isinstance(legacy_data, dict) else None
            journal_exists = isinstance(owner, str) and (folder / f"session-{owner}.json").exists()
        except (OSError, UnicodeError, ValueError, RecursionError):
            journal_exists = False
        legacy = None if journal_exists else self.load_session()
        if legacy is not None and legacy not in sessions:
            sessions.append(legacy)
        if not sessions:
            return None
        return UnsavedBackupSession(tabs=[tab for session in sessions for tab in session.tabs],
                                   current_index=sessions[0].current_index)

    def archive_recovered_sources(self) -> None:
        """Keep old snapshots as evidence after a new durable checkpoint exists."""
        for path, data in self._recovered_sources:
            lease = QLockFile(str(path) + ".lock")
            lease.setStaleLockTime(0)
            if not lease.tryLock(0):
                continue
            try:
                if path.read_bytes() == data:
                    folder = path.parent / "recovered"
                    folder.mkdir(exist_ok=True)
                    path.rename(folder / f"{path.stem}-{uuid.uuid4().hex}.json")
            except OSError as error:
                get_logger().exception(error, "Recovered journal was retained", level=LogLevel.WARNING,
                                       action="archive_recovery_journal")
            finally:
                lease.unlock()
        self._recovered_sources = []

    def _preserve_legacy_backup(self) -> None:
        """Retain older, unowned recovery data before updating compatibility data."""
        if self.owner_id is None or not self.backup_path.exists():
            return
        data = self.backup_path.read_bytes()
        try:
            payload = json.loads(data)
            owner = payload.get("recovery_owner") if isinstance(payload, dict) else None
        except (ValueError, UnicodeError, RecursionError):
            owner = None
        if owner == self.owner_id:
            return
        if isinstance(owner, str) and (self.backup_path.parent / "sessions" / f"session-{owner}.json").is_file():
            return
        folder = self.backup_path.parent / "sessions" / "recovered"
        folder.mkdir(parents=True, exist_ok=True)
        archive = folder / f"legacy-{hashlib.sha256(data).hexdigest()}.json"
        try:
            with archive.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            if archive.read_bytes() != data:
                raise FileExistsError("Legacy recovery archive differs; original was retained") from None

    def load(self) -> UnsavedBackup | None:
        """現在の未保存バックアップから文書を読み込む。"""
        session = self.load_session()
        if session is None or not session.tabs:
            return None
        return session.tabs[min(max(session.current_index, 0), len(session.tabs) - 1)]

    def load_session(self) -> UnsavedBackupSession | None:
        """既定のパスから未保存セッションを読み込む。"""
        return self.load_session_from_path(self.backup_path)

    def load_session_from_path(self, load_file_path: Path) -> UnsavedBackupSession | None:
        """指定パスのバックアップをセッションとして読み込む。"""
        if not load_file_path.exists():
            return None

        try:
            load_data: dict[str, Any] = json.loads(
                load_file_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError, RecursionError) as error:
            get_logger().exception(
                error,
                "Unsaved backup could not be loaded",
                level=LogLevel.WARNING,
                action="load_unsaved_backup",
                context={"load_file_path": load_file_path},
            )
            return None

        if not isinstance(load_data, dict):
            return None
        tabs_data = load_data.get("tabs")
        if isinstance(tabs_data, list):
            tabs = [
                backup
                for tab_data in tabs_data
                if isinstance(tab_data, dict)
                for backup in [self._backup_from_data(tab_data)]
                if backup is not None
            ]
            if not tabs:
                return None
            current_index = load_data.get("current_index", 0)
            if not isinstance(current_index, int):
                current_index = 0
            return UnsavedBackupSession(
                tabs=tabs,
                current_index=min(max(current_index, 0), len(tabs) - 1),
            )

        backup = self._backup_from_data(load_data)
        if backup is None:
            return None
        return UnsavedBackupSession(tabs=[backup], current_index=0)

    def _backup_from_data(self, load_data: dict[str, Any]) -> UnsavedBackup | None:
        """保存情報を未保存文書のモデルに変換する。"""
        text = load_data.get("text")
        encoding = load_data.get("encoding")
        save_file_path = load_data.get("save_file_path")
        if not isinstance(text, str) or not isinstance(encoding, str):
            return None

        return UnsavedBackup(
            text=text,
            encoding=encoding,
            save_file_path=Path(save_file_path) if isinstance(save_file_path, str) else None,
            marker_state=(load_data["marker_state"] if isinstance(load_data.get("marker_state"), dict)
                          else {"invalid": load_data["marker_state"]} if load_data.get("marker_state") is not None else None),
            text_modified=bool(load_data["text_modified"]) if type(load_data.get("text_modified")) is bool else True,
        )

    def save(self, backup: UnsavedBackup) -> bool:
        """未保存文書1件をバックアップする。"""
        return self.save_session(UnsavedBackupSession(tabs=[backup]))

    def save_session(self, session: UnsavedBackupSession) -> bool:
        """複数文書の未保存セッションを保存する。"""
        try:
            if not self._acquire_journal():
                return False
        except OSError as error:
            get_logger().exception(error, "Recovery journal unavailable", action="save_recovery_journal")
            return False
        if self.journal_path is not None and not self._write_session(self.journal_path, session):
            return False
        try:
            self._preserve_legacy_backup()
        except OSError as error:
            get_logger().exception(error, "Legacy recovery data was retained", action="preserve_legacy_recovery")
            return False
        return self._write_session(self.backup_path, session)

    def save_history_snapshot(self, session: UnsavedBackupSession) -> Path | None:
        """復元用の履歴スナップショットを保存する。"""
        if not session.tabs:
            return None

        history_folder = self.backup_path.parent / "history"
        timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        snapshot_path = history_folder / f"unsaved_backup-{timestamp}.json"
        if not self._write_session(snapshot_path, session):
            return None
        self._prune_history()
        return snapshot_path

    def history_snapshots(self) -> list[Path]:
        """利用可能な履歴スナップショットを列挙する。"""
        history_folder = self.backup_path.parent / "history"
        if not history_folder.exists():
            return []
        return sorted(
            (
                item
                for item in history_folder.iterdir()
                if re.fullmatch(r"unsaved_backup-[0-9]{8}-[0-9]{6}-[0-9]{6}\.json", item.name)
                and item.is_file()
                and not item.is_symlink()
            ),
            key=lambda item: item.name,
            reverse=True,
        )

    def _write_session(
        self,
        save_file_path: Path,
        session: UnsavedBackupSession,
    ) -> bool:
        """未保存セッションを指定ファイルに書き出す。"""
        tabs = session.tabs
        if not tabs:
            self.clear()
            return True

        temporary_file_path: Path | None = None
        try:
            save_file_path.parent.mkdir(parents=True, exist_ok=True)
            save_data = {
                "version": 3,
                "recovery_owner": self.owner_id,
                "current_index": min(max(session.current_index, 0), len(tabs) - 1),
                "tabs": [
                    {
                        "text": tab.text,
                        "encoding": tab.encoding,
                        "marker_state": tab.marker_state,
                        "text_modified": tab.text_modified,
                        "save_file_path": (
                            str(tab.save_file_path)
                            if tab.save_file_path is not None
                            else None
                        ),
                    }
                    for tab in tabs
                ],
            }
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=save_file_path.parent,
                delete=False,
            ) as temporary_file:
                temporary_file_path = Path(temporary_file.name)
                json.dump(save_data, temporary_file, ensure_ascii=False, indent=2)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            temporary_file_path.replace(save_file_path)
        except (OSError, UnicodeError, ValueError, TypeError) as error:
            if temporary_file_path is not None:
                try:
                    temporary_file_path.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    get_logger().exception(
                        cleanup_error,
                        "Temporary unsaved-backup file could not be removed",
                        level=LogLevel.WARNING,
                        action="cleanup_unsaved_backup_temp",
                        context={"save_file_path": temporary_file_path},
                    )
            get_logger()(
                error,
                "Unsaved backup could not be saved",
                action="save_unsaved_backup",
                context={"save_file_path": save_file_path},
            )
            return False
        return True

    def _prune_history(self) -> None:
        """保持条件を超えた履歴スナップショットを整理する。"""
        snapshots = self.history_snapshots()
        for snapshot_path in snapshots[self.HISTORY_RETENTION_COUNT :]:
            try:
                snapshot_path.unlink(missing_ok=True)
            except OSError as error:
                get_logger().exception(
                    error,
                    "Old unsaved-backup snapshot could not be removed",
                    level=LogLevel.WARNING,
                    action="prune_unsaved_backup_history",
                    context={"save_file_path": snapshot_path},
                )
                continue

    def clear(self) -> None:
        """現在の未保存バックアップを消す。"""
        try:
            if self.journal_path is not None:
                if self.journal_path.exists() and not self._acquire_journal():
                    return
                self.journal_path.unlink(missing_ok=True)
            if self.owner_id is None:
                self.backup_path.unlink(missing_ok=True)
            elif self.backup_path.exists():
                data = json.loads(self.backup_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("recovery_owner") == self.owner_id:
                    self.backup_path.unlink(missing_ok=True)
        except (OSError, UnicodeError, ValueError, RecursionError) as error:
            get_logger().exception(
                error,
                "Unsaved backup could not be cleared",
                level=LogLevel.WARNING,
                action="clear_unsaved_backup",
                context={"save_file_path": self.backup_path},
            )
            return
