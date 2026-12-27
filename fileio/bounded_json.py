"""Bound local JSON before decoding; never modify rejected input files."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_JSON_DEPTH = 64
MAX_JSON_NODES = 100_000
MAX_JSON_ITEMS = 10_000
MAX_JSON_STRING = 1024 * 1024
MAX_MACRO_STEPS = 1000


class JsonLimitError(ValueError):
    """The input exceeds a documented local configuration limit."""


def read_json_text(load_file_path: Path, *, encoding: str = "utf-8") -> str:
    """Use a bounded read even when a file grows after stat()."""
    with load_file_path.open("rb") as stream:
        data = stream.read(MAX_JSON_BYTES + 1)
    if len(data) > MAX_JSON_BYTES:
        raise JsonLimitError("JSON exceeds 8 MiB")
    return data.decode(encoding)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON number: {value}")


def bounded_json_loads(
    load_text: str, *, object_pairs_hook: Callable[[list[tuple[str, Any]]], Any] = _unique_object,
) -> Any:
    """Check nesting before the stdlib decoder, then bound the decoded tree.

    This is a resource guard, not a replacement for each format's schema.
    JSON has no executable references; reference expansion remains the caller's
    responsibility and is never performed by this loader.
    """
    if len(load_text) > MAX_JSON_BYTES or len(load_text.encode("utf-8")) > MAX_JSON_BYTES:
        raise JsonLimitError("JSON exceeds 8 MiB")
    depth = 0
    quoted = escaped = False
    for character in load_text:
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise JsonLimitError("JSON nesting exceeds 64 levels")
        elif character in "]}":
            depth -= 1
    try:
        value = json.loads(load_text, object_pairs_hook=object_pairs_hook, parse_constant=_reject_constant)
    except RecursionError as error:
        raise JsonLimitError("JSON nesting exceeds decoder limit") from error
    pending = [value]
    nodes = 0
    while pending:
        item = pending.pop()
        nodes += 1
        if nodes > MAX_JSON_NODES:
            raise JsonLimitError("JSON exceeds 100000 values")
        if isinstance(item, (dict, list)):
            if len(item) > MAX_JSON_ITEMS:
                raise JsonLimitError("JSON container exceeds 10000 entries")
            if isinstance(item, dict):
                pending.extend(item.keys())
                pending.extend(item.values())
            else:
                pending.extend(item)
        elif isinstance(item, str) and len(item) > MAX_JSON_STRING:
            raise JsonLimitError("JSON string exceeds 1048576 characters")
    return value


def read_json(load_file_path: Path, *, encoding: str = "utf-8") -> Any:
    return bounded_json_loads(read_json_text(load_file_path, encoding=encoding))
