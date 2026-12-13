"""Explicit conversion from complete JSON values to one-record-per-line JSONL."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from editor.auto_indent import IndentError
from editor.json_structure import format_json_inline, parse_json_structure


@dataclass(frozen=True)
class JsonlConversion:
    text: str
    record_count: int


def convert_to_jsonl(source: str) -> JsonlConversion:
    """Preserve complete root values, including arrays; never flatten records.

    Complete JSON values may be separated by JSON whitespace. All records are
    validated before a result is returned. Strings/escapes/numbers remain exact.
    """
    if len(source) > 1_000_000:
        raise IndentError('indent.limit')
    depth = 0
    for token in re.finditer(r'"(?:[^"\\]|\\.)*"|[\[\]{}]', source):
        if token[0] in {'[', '{'}:
            depth += 1
            if depth > 100:
                raise IndentError('indent.limit', token.start())
        elif token[0] in {']', '}'}:
            depth -= 1
    decoder = json.JSONDecoder(parse_int=str, parse_float=str)
    position = 0
    records: list[str] = []
    while position < len(source):
        while position < len(source) and source[position] in ' \r\n\t':
            position += 1
        if position == len(source):
            break
        if len(records) >= 20_000:
            raise IndentError('indent.limit', position)
        start = position
        try:
            _, position = decoder.raw_decode(source, position)
        except (ValueError, RecursionError) as error:
            if isinstance(error, RecursionError):
                raise IndentError('indent.limit', start) from error
            raise IndentError('indent.json_error', getattr(error, 'pos', start), detail=str(error)) from error
        record = source[start:position]
        try:
            structure = parse_json_structure(record)
        except (ValueError, RecursionError) as error:
            if isinstance(error, RecursionError):
                raise IndentError('indent.limit', start) from error
            raise IndentError('indent.json_error', start + getattr(error, 'pos', 0), detail=str(error)) from error
        if structure.duplicates:
            raise IndentError('indent.duplicate', start)
        records.append(format_json_inline(record))
        if position < len(source) and source[position] not in ' \r\n\t':
            raise IndentError('jsonl_convert.separator', position)
    if not records:
        raise IndentError('indent.json_error', detail='Empty JSON document')
    newline = '\r\n' if '\r\n' in source else '\n'
    result = newline.join(records) + (newline if source.endswith(('\r', '\n')) else '')
    return JsonlConversion(result, len(records))
