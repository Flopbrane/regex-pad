"""Bounded, strictly decoded text pages; never write to the source file."""
from __future__ import annotations

import codecs
import os
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from fileio.read_policy import inspect_text_source

PAGE_CHARACTERS = 32_768
READ_BYTES = 4_096
MAX_CHECKPOINTS = 128
TEXT_ENCODINGS = frozenset({"utf-8", "utf-8-sig", "cp932", "shift_jis", "euc_jp",
                            "utf-16", "utf-16-le", "utf-16-be"})


class SourceChangedError(OSError):
    """The path or opened file no longer matches the original metadata."""


class ReadCancelled(Exception):
    """A user cancelled a bounded read or scan."""


def fingerprint(info: os.stat_result) -> tuple[int, ...]:
    # Windows Python 3.12 stat/fstat can report different ctime semantics.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


@dataclass(frozen=True)
class Cursor:
    offset: int = 0
    state: tuple[bytes, int] = (b"", 0)
    pending: str = ""
    eof: bool = False
    character: int = 0
    line: int = 1
    column: int = 1
    previous_cr: bool = False


@dataclass(frozen=True)
class TextPage:
    index: int
    text: str
    start: Cursor
    end: Cursor
    last: bool


class PartialReader:
    """Use bounded checkpoints; evicted ranges can be rescanned with cancellation.

    One worker owns the reader at a time. Page boundaries are decoded character
    boundaries, including UTF-16 surrogate pairs and legacy multibyte encodings.
    """

    def __init__(self, load_file_path: Path, encoding: str) -> None:
        self.load_file_path = load_file_path
        self.encoding = codecs.lookup(encoding).name
        if self.encoding not in TEXT_ENCODINGS:
            # Incremental binary transformation codecs must never decode input.
            raise LookupError("Unsupported partial-view text encoding")
        self.signature = fingerprint(inspect_text_source(load_file_path))
        decoder = codecs.getincrementaldecoder(self.encoding)(errors="strict")
        self.initial = Cursor(state=decoder.getstate())
        self.checkpoints: OrderedDict[int, Cursor] = OrderedDict()

    def _verify(self, info: os.stat_result) -> None:
        if fingerprint(info) != self.signature:
            raise SourceChangedError("Source changed; reopen the partial view")

    def _remember(self, index: int, cursor: Cursor) -> None:
        self.checkpoints[index] = cursor
        self.checkpoints.move_to_end(index)
        while len(self.checkpoints) > MAX_CHECKPOINTS:
            self.checkpoints.popitem(last=False)

    def read_page(
        self, index: int, cancel: Event,
        progress: Callable[[int], None] = lambda page: None,
    ) -> TextPage:
        if index < 0:
            raise ValueError("Negative page")
        self._verify(inspect_text_source(self.load_file_path))
        candidates = [key for key in self.checkpoints if key <= index]
        current = max(candidates, default=0)
        cursor = self.checkpoints.get(current, self.initial)
        with self.load_file_path.open("rb") as stream:
            self._verify(os.fstat(stream.fileno()))
            stream.seek(cursor.offset)
            decoder = codecs.getincrementaldecoder(self.encoding)(errors="strict")
            decoder.setstate(cursor.state)
            pending, eof = cursor.pending, cursor.eof

            def take(count: int) -> str:
                nonlocal pending, eof
                pieces: list[str] = []
                while count:
                    if cancel.is_set():
                        raise ReadCancelled()
                    if not pending:
                        if eof:
                            break
                        load_data = stream.read(READ_BYTES)
                        eof = not load_data
                        pending = decoder.decode(load_data, final=eof)
                        continue
                    part, pending = pending[:count], pending[count:]
                    pieces.append(part)
                    count -= len(part)
                return "".join(pieces)

            while True:
                if cancel.is_set():
                    raise ReadCancelled()
                if current % 32 == 0 or current == index:
                    self._verify(os.fstat(stream.fileno()))
                    self._verify(inspect_text_source(self.load_file_path))
                    progress(current)
                start = cursor
                text = take(PAGE_CHARACTERS)
                lookahead = take(1)
                pending = lookahead + pending
                line, column, previous_cr = start.line, start.column, start.previous_cr
                for character in text:
                    if character == "\r":
                        line, column, previous_cr = line + 1, 1, True
                    elif character == "\n":
                        line += not previous_cr
                        column, previous_cr = 1, False
                    else:
                        column, previous_cr = column + 1, False
                cursor = Cursor(stream.tell(), decoder.getstate(), pending, eof,
                                start.character + len(text), line, column, previous_cr)
                last = not lookahead
                if current == index:
                    self._verify(os.fstat(stream.fileno()))
                    self._verify(inspect_text_source(self.load_file_path))
                    if cancel.is_set():
                        raise ReadCancelled()
                    self._remember(current, start)
                    if not last:
                        self._remember(current + 1, cursor)
                    return TextPage(current, text, start, cursor, last)
                if last:
                    raise IndexError("Page is past the end of the file")
                current += 1
                self._remember(current, cursor)
