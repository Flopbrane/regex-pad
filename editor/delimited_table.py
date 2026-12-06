"""Convert explicitly delimited text to a Markdown table without guessing columns."""

from __future__ import annotations

import csv
import io
import re
from html import escape


class DelimitedTableError(ValueError):
    """Describe invalid input using a translation key and formatting values."""

    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


def _normalize_space_runs(source: str, *, single_space: bool) -> str:
    """Normalize SSV separators outside quotes, ignoring line-edge whitespace."""
    if "\x1f" in source:
        raise DelimitedTableError("delimited_table.control_character")
    result: list[str] = []
    quoted = False
    field_start = True
    index = 0
    while index < len(source):
        character = source[index]
        if character == '"':
            if quoted and source[index:index + 2] == '""':
                result.append('""')
                index += 2
                continue
            if quoted or field_start:
                quoted = not quoted
        if not quoted and character in " \t":
            end = index + 1
            while end < len(source) and source[end] in " \t":
                end += 1
            run = source[index:end]
            at_line_edge = (
                index == 0 or source[index - 1] in "\r\n"
                or end == len(source) or source[end] in "\r\n"
            )
            if not at_line_edge:
                is_separator = single_space or len(run) >= 2 or "\t" in run
                result.append("\x1f" if is_separator else run)
                field_start = is_separator
            index = end
            continue
        result.append(character)
        field_start = not quoted and character in "\r\n"
        index += 1
    return "".join(result)


def _cell_markdown(value: str) -> str:
    """Keep cell text literal, including pipes, HTML, and embedded line breaks."""
    value = escape(value, quote=False).replace("\\", "&#92;")
    for character, entity in (
        ("|", "&#124;"), ("`", "&#96;"), ("*", "&#42;"),
        ("_", "&#95;"), ("[", "&#91;"), ("]", "&#93;"),
        ("~", "&#126;"),
    ):
        value = value.replace(character, entity)
    return value.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")


def delimited_to_markdown(
    source: str,
    mode: str = "csv",
    *,
    first_row_header: bool = True,
    merge_last: bool = False,
    column_label: str = "Column {number}",
) -> str:
    """Read CSV/TSV/semicolon/SSV, reject uneven rows, and emit a literal table.

    ``ssv`` collapses spaces between unquoted fields. ``spaces`` separates on
    two or more spaces or a tab, preserving single spaces such as date/time.
    Optional SSV overflow merging is explicit and uses the first row's width.
    """
    delimiters = {"csv": ",", "tsv": "\t", "semicolon": ";", "ssv": "\x1f", "spaces": "\x1f"}
    if mode not in delimiters:
        raise DelimitedTableError("delimited_table.invalid_mode")
    source = source.removeprefix("\ufeff")
    if not source.strip():
        raise DelimitedTableError("delimited_table.empty")
    if mode in {"ssv", "spaces"}:
        source = _normalize_space_runs(source, single_space=mode == "ssv")
    reader = csv.reader(
        io.StringIO(source, newline=""), delimiter=delimiters[mode],
        strict=True,
    )
    rows: list[list[str]] = []
    try:
        for row in reader:
            # Actual blank lines are ignored; explicit empty cells are retained.
            if not row:
                continue
            if not rows:
                width = len(row)
                if width < 2:
                    raise DelimitedTableError("delimited_table.no_columns")
            if rows and len(row) != len(rows[0]):
                width = len(rows[0])
                if merge_last and mode in {"ssv", "spaces"} and len(row) > width:
                    row = row[:width - 1] + [" ".join(row[width - 1:])]
                else:
                    raise DelimitedTableError(
                        "delimited_table.width", line=reader.line_num,
                        expected=width, actual=len(row),
                    )
            rows.append(row)
    except csv.Error as error:
        raise DelimitedTableError("delimited_table.csv_error", line=reader.line_num) from error
    if not rows:
        raise DelimitedTableError("delimited_table.empty")
    headers = rows.pop(0) if first_row_header else [
        column_label.format(number=index + 1) for index in range(len(rows[0]))
    ]
    rendered = ["| " + " | ".join(_cell_markdown(cell) for cell in headers) + " |"]
    rendered.append("| " + " | ".join("---" for _ in headers) + " |")
    rendered.extend("| " + " | ".join(_cell_markdown(cell) for cell in row) + " |" for row in rows)
    return "\n".join(rendered)


def suggest_delimiter(source: str) -> str:
    """Suggest only a UI default; users always review the selected format."""
    try:
        dialect = csv.Sniffer().sniff(source[:8192], delimiters=",\t;")
        return {",": "csv", "\t": "tsv", ";": "semicolon"}[dialect.delimiter]
    except csv.Error:
        return "spaces" if re.search(r"\S {2,}\S", source) else "ssv"
