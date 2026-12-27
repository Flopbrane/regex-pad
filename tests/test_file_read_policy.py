"""Bound reads using tiny fixtures; no exhaustion or native font experiments."""
from pathlib import Path

import pytest

from fileio import read_policy
from fileio.file_manager import FileManager


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp932"])
def test_decoding_and_newlines_preserve_source(tmp_path: Path, encoding: str) -> None:
    path = tmp_path / "draft.txt"
    original = "日本語\r\nsecond\rthird\n@font-face {font-family: emoji}".encode(encoding)
    path.write_bytes(original)
    assert FileManager().load_text(path, encoding) == "日本語\nsecond\nthird\n@font-face {font-family: emoji}"
    assert path.read_bytes() == original


@pytest.mark.parametrize("suffix", sorted(read_policy.FONT_FILE_SUFFIXES))
def test_fonts_refused_without_opening(tmp_path: Path, suffix: str) -> None:
    # Nonexistent files prove refusal precedes both parsing and reading.
    with pytest.raises(read_policy.FileReadRejected, match="font"):
        FileManager().load_text(tmp_path / ("dummy" + suffix.upper()))


def test_hard_limit_cannot_be_overridden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "draft.txt"
    path.write_bytes(b"123456789")
    monkeypatch.setattr(read_policy, "MAX_TEXT_FILE_BYTES", 8)
    with pytest.raises(read_policy.FileReadRejected, match="size"):
        FileManager().load_text(path, max_bytes=100)
    assert path.read_bytes() == b"123456789"


def test_growth_before_opened_handle_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "draft.txt"
    path.write_bytes(b"123456789")
    monkeypatch.setattr(read_policy, "inspect_text_file", lambda path: 1)
    with pytest.raises(read_policy.FileReadRejected, match="size"):
        FileManager().load_text(path, max_bytes=8)


def test_growth_after_handle_check_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "draft.txt"
    path.write_bytes(b"12")
    original_open = Path.open
    reads = []

    class GrowingStream:
        def __enter__(self):
            self.stream = original_open(path, "rb")
            return self

        def __exit__(self, *args):
            self.stream.close()

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            reads.append(size)
            with original_open(path, "ab") as writer:
                writer.write(b"3456789")
            return self.stream.read(size)

    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: GrowingStream())
    with pytest.raises(read_policy.FileReadRejected, match="size"):
        FileManager().load_text(path, max_bytes=8)
    assert reads == [9]


def test_memory_error_becomes_controlled_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "draft.txt"
    path.write_bytes(b"original")

    def fail(*args, **kwargs):
        raise MemoryError("synthetic only")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fail)
        with pytest.raises(read_policy.FileReadRejected, match="memory"):
            FileManager().load_text(path)
    assert path.read_bytes() == b"original"


def test_regular_file_required(tmp_path: Path) -> None:
    with pytest.raises(read_policy.FileReadRejected, match="not_regular"):
        FileManager().load_text(tmp_path)
