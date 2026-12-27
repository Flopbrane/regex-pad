"""Reject oversized/non-text inputs before decoding; never probe native fonts."""
from __future__ import annotations

import stat
from pathlib import Path

WARN_TEXT_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_FILE_BYTES = 64 * 1024 * 1024
FONT_FILE_SUFFIXES = frozenset({".ttf", ".otf", ".ttc", ".otc", ".woff", ".woff2", ".fon", ".fnt"})


class FileReadRejected(ValueError):
    """A controlled refusal; callers must retain the current document."""

    def __init__(self, reason: str, *, size: int = 0, limit: int = 0) -> None:
        self.reason = reason
        self.size = size
        self.limit = limit
        super().__init__(f"File read refused: {reason}")


def check_size(size: int, limit: int | None = None) -> None:
    maximum = MAX_TEXT_FILE_BYTES if limit is None else min(limit, MAX_TEXT_FILE_BYTES)
    if size > maximum:
        raise FileReadRejected("size", size=size, limit=maximum)


def inspect_text_file(load_file_path: Path) -> int:
    """Stat only. Extension checks reject direct font inputs without parsing them."""
    if load_file_path.suffix.casefold() in FONT_FILE_SUFFIXES:
        raise FileReadRejected("font")
    info = load_file_path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise FileReadRejected("not_regular")
    check_size(info.st_size)
    return info.st_size
