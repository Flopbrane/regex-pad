"""Launch a user-selected wp-conv executable as an independent application."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QProcess


def resolve_converter_executable(configured_path: str, base_dir: Path) -> Path:
    if not configured_path:
        raise ValueError("converter_not_configured")
    load_file_path = Path(configured_path)
    if not load_file_path.is_absolute():
        load_file_path = base_dir / load_file_path
    load_file_path = load_file_path.resolve(strict=True)
    if not load_file_path.is_file() or load_file_path.suffix.lower() != ".exe":
        raise ValueError("converter_executable_required")
    return load_file_path


def launch_converter(configured_path: str, base_dir: Path) -> bool:
    load_file_path = resolve_converter_executable(configured_path, base_dir)
    # Current wp-conv main.py explicitly supports --gui. No document is sent,
    # no command shell is used, and the child outlives the editor if needed.
    started, _process_id = QProcess.startDetached(str(load_file_path), ["--gui"], str(load_file_path.parent))
    return started
