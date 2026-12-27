"""テキストファイルの読込、保存と改行コードを扱う。"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from fileio import read_policy


class FileManager:
    """文字コードと改行を扱うテキストファイル操作。"""
    def load_text(
        self, load_file_path: Path, encoding: str = "utf-8", *, max_bytes: int | None = None,
    ) -> str:
        """指定された文字コードで本文を読み込む。"""
        try:
            read_policy.check_size(read_policy.inspect_text_file(load_file_path), max_bytes)
            maximum = read_policy.MAX_TEXT_FILE_BYTES if max_bytes is None else min(max_bytes, read_policy.MAX_TEXT_FILE_BYTES)
            with load_file_path.open("rb") as stream:
                # Validate the opened file too, and cap the read if it grows.
                read_policy.check_size(os.fstat(stream.fileno()).st_size, maximum)
                load_data = stream.read(maximum + 1)
            read_policy.check_size(len(load_data), maximum)
            text = load_data.decode(encoding)
            return text.replace("\r\n", "\n").replace("\r", "\n")
        except MemoryError as error:
            raise read_policy.FileReadRejected("memory") from error

    def save_text(
        self,
        save_file_path: Path,
        save_data: str,
        encoding: str = "utf-8",
        newline_code: str = "lf",
        *,
        before_replace: Callable[[], None] | None = None,
    ) -> None:
        """指定の文字コードと改行方式で本文を書き込む。"""
        save_file_path.parent.mkdir(parents=True, exist_ok=True)
        normalized_save_data = self._normalize_newlines(save_data, newline_code)
        temporary_file_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding=encoding,
                newline="",
                dir=save_file_path.parent,
                delete=False,
            ) as temporary_file:
                temporary_file_path = Path(temporary_file.name)
                temporary_file.write(normalized_save_data)
            if before_replace is not None:
                before_replace()
            temporary_file_path.replace(save_file_path)
        finally:
            if temporary_file_path is not None:
                with suppress(OSError):
                    temporary_file_path.unlink(missing_ok=True)

    def _normalize_newlines(self, save_data: str, newline_code: str) -> str:
        """本文の改行を指定形式にそろえる。"""
        normalized_data = save_data.replace("\r\n", "\n").replace("\r", "\n")
        if newline_code == "crlf":
            return normalized_data.replace("\n", "\r\n")
        if newline_code == "cr":
            return normalized_data.replace("\n", "\r")
        return normalized_data
