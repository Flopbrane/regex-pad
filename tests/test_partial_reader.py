"""Bounded paging, encoding boundaries, cancellation and source identity."""
from pathlib import Path
from threading import Event

import pytest

from fileio import partial_reader
from fileio.partial_reader import PartialReader, ReadCancelled, SourceChangedError
from fileio.read_policy import FileReadRejected


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp932", "shift_jis", "euc_jp",
                                     "utf-16", "utf-16-le", "utf-16-be"])
def test_pages_reconstruct_text_and_positions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, encoding: str):
    monkeypatch.setattr(partial_reader, "PAGE_CHARACTERS", 7)
    monkeypatch.setattr(partial_reader, "READ_BYTES", 3)
    text = "日本語と英字abc\r\n次の行\rさらに\n終わり" * 4
    if encoding.startswith("utf"):
        text += "😀𠮷"
    path = tmp_path / "input.txt"
    original = text.encode(encoding)
    path.write_bytes(original)
    reader = PartialReader(path, encoding)
    pages = []
    for index in range(100):
        page = reader.read_page(index, Event())
        pages.append(page)
        assert len(page.text) <= 7
        assert page.start.character == index * 7
        prefix = text[:index * 7].replace("\r\n", "\n").replace("\r", "\n")
        assert page.start.line == prefix.count("\n") + 1
        assert page.start.column == len(prefix.rsplit("\n", 1)[-1]) + 1
        if page.last:
            break
    assert "".join(page.text for page in pages) == text
    assert reader.read_page(1, Event()).text == text[7:14]
    assert path.read_bytes() == original


def test_checkpoint_eviction_keeps_backward_navigation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(partial_reader, "PAGE_CHARACTERS", 5)
    monkeypatch.setattr(partial_reader, "READ_BYTES", 3)
    monkeypatch.setattr(partial_reader, "MAX_CHECKPOINTS", 3)
    path = tmp_path / "input.txt"
    text = "0123456789" * 40
    path.write_text(text, encoding="utf-8")
    reader = PartialReader(path, "utf-8")
    assert reader.read_page(60, Event()).text == text[300:305]
    assert len(reader.checkpoints) <= 3
    assert reader.read_page(1, Event()).text == text[5:10]
    assert len(reader.checkpoints) <= 3


@pytest.mark.parametrize("size", [0, 5, 10, 11])
def test_eof_and_empty_pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: int):
    monkeypatch.setattr(partial_reader, "PAGE_CHARACTERS", 5)
    path = tmp_path / "input.txt"
    path.write_bytes(b"x" * size)
    reader = PartialReader(path, "utf-8")
    last_index = max(0, (size - 1) // 5)
    assert reader.read_page(last_index, Event()).last
    with pytest.raises(IndexError):
        reader.read_page(last_index + 1, Event())


@pytest.mark.parametrize("change", ["append", "replace", "during_read"])
def test_file_change_refuses_stale_page(tmp_path: Path, change: str):
    path = tmp_path / "input.txt"
    path.write_text("original", encoding="utf-8")
    reader = PartialReader(path, "utf-8")

    def modify(_index=0):
        if change == "replace":
            replacement = tmp_path / "replacement.txt"
            replacement.write_text("original", encoding="utf-8")
            replacement.replace(path)
        else:
            with path.open("ab") as stream:
                stream.write(b"new")

    if change != "during_read":
        modify()
    with pytest.raises(SourceChangedError):
        reader.read_page(0, Event(), modify if change == "during_read" else lambda index: None)


def test_cancel_during_distant_page_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(partial_reader, "PAGE_CHARACTERS", 5)
    path = tmp_path / "input.txt"
    path.write_text("text" * 100, encoding="utf-8")
    cancel = Event()
    reader = PartialReader(path, "utf-8")
    with pytest.raises(ReadCancelled):
        reader.read_page(50, cancel, lambda index: cancel.set())


def test_font_and_decode_failure_are_not_parsed_or_replaced(tmp_path: Path):
    with pytest.raises(FileReadRejected, match="font"):
        PartialReader(tmp_path / "not_a_real_font.woff2", "utf-8")
    path = tmp_path / "invalid.txt"
    path.write_bytes(b"\xff")
    with pytest.raises(UnicodeError):
        PartialReader(path, "utf-8").read_page(0, Event())
    assert path.read_bytes() == b"\xff"


@pytest.mark.parametrize("encoding", ["zlib_codec", "bz2_codec", "hex_codec", "utf-7"])
def test_only_supported_text_decoders_are_used(tmp_path: Path, encoding: str):
    with pytest.raises(LookupError, match="Unsupported"):
        PartialReader(tmp_path / "not_opened.txt", encoding)


def test_over_64_mib_single_line_reads_only_bounded_amount(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "large.txt"
    with path.open("wb") as stream:
        stream.write(b"start")
        stream.seek(65 * 1024 * 1024)
        stream.write(b"end")
    original_open = Path.open
    reads = []

    class TrackedStream:
        def __enter__(self):
            self.stream = original_open(path, "rb")
            return self

        def __exit__(self, *args):
            self.stream.close()

        def read(self, size):
            reads.append(size)
            assert 0 < size <= partial_reader.READ_BYTES
            return self.stream.read(size)

        def fileno(self):
            return self.stream.fileno()

        def seek(self, offset):
            return self.stream.seek(offset)

        def tell(self):
            return self.stream.tell()

    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: TrackedStream())
    reader = PartialReader(path, "utf-8")
    page = reader.read_page(0, Event())
    assert page.text.startswith("start")
    assert len(page.text) == partial_reader.PAGE_CHARACTERS
    assert not page.last
    assert sum(reads) <= partial_reader.PAGE_CHARACTERS + partial_reader.READ_BYTES
    path.unlink()
