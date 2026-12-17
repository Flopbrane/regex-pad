"""wp-conv と Regex-Pad で共有する @@@style の文法です。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

SCHEMA_PATH = (
    Path(__file__).resolve().parent / "dictionaries" / "marker_style_schema.json"
)
MARKER = re.compile(r'^@@@([A-Z]+)(?:\(style="([^"]*)"\))?$')
COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")
LENGTH = re.compile(r"(?:0|(?:[0-9]+(?:\.[0-9]+)?)(?:px|em|rem|%))\Z")
BORDER = re.compile(r"[0-9]+(?:\.[0-9]+)?px (?:solid|dashed|dotted|double) #[0-9a-fA-F]{6}\Z")
LINE_HEIGHT = re.compile(r"[0-9]+(?:\.[0-9]+)?\Z")
COLUMN = re.compile(r"column-([1-9][0-9]*)-(background-color|font-weight)\Z")


class MarkerStyleError(ValueError):
    """不正な装飾指定の説明です。"""


@lru_cache(maxsize=1)
def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def parse_marker(line: str) -> tuple[str, dict[str, str]] | None:
    """独立行のマーカーを解析します。通常の本文は None にします。"""
    stripped = line.strip()
    if not stripped.startswith("@@@"):
        return None
    match = MARKER.fullmatch(stripped)
    if not match:
        raise MarkerStyleError('@@@ の括弧と style="..." を確認してください。')
    name, value = match.groups()
    rules = schema()
    roles = rules["roles"]
    if name not in roles and name not in {"TABLE", "END"}:
        raise MarkerStyleError(f"未対応のマーカーです: @@@{name}")
    if value is None:
        return name, {}
    if name == "END":
        if value.strip():
            raise MarkerStyleError(f"@@@{name} の style には装飾項目を指定できません。")
        return name, {}
    allowed = set(
        rules["table_properties"] if name == "TABLE" else rules["role_properties"]
    )
    if name == "TABLE":
        allowed.difference_update({"column-N-background-color", "column-N-font-weight"})
    result: dict[str, str] = {}
    for item in value.split(";"):
        if not item.strip():
            continue
        key, separator, content = item.partition(":")
        key, content = key.strip(), content.strip()
        if not separator or not content:
            raise MarkerStyleError(f"装飾指定を確認してください: {item.strip()}")
        if key in result:
            raise MarkerStyleError(f"装飾項目が重複しています: {key}")
        if key not in allowed and not (name == "TABLE" and COLUMN.fullmatch(key)):
            raise MarkerStyleError(f"@@@{name} で使えない装飾項目です: {key}")
        valid = _valid_value(key, content)
        if not valid:
            raise MarkerStyleError(f"{key} の値が不正です: {content}")
        result[key] = content
    return name, result


def _valid_value(key: str, value: str) -> bool:
    if key in {
        "color",
        "background-color",
        "border-color",
        "header-background-color",
        "tbody-stripe",
    } or key.endswith("-background-color"):
        return bool(COLOR.fullmatch(value))
    if key in {"out-border", "in-border", "header-border"}:
        return bool(BORDER.fullmatch(value))
    if key in {"padding", "margin", "cell-padding"}:
        parts = value.split()
        return 1 <= len(parts) <= 4 and all(
            bool(LENGTH.fullmatch(part)) or (key == "margin" and part == "auto")
            for part in parts
        )
    if key in {"width", "max-width"} and value == "fit-content":
        return True
    if key == "font-size" and value == "inherit":
        return True
    if key == "border-style":
        return value in {"solid", "dashed", "dotted", "double"}
    if key == "line-height":
        return bool(LINE_HEIGHT.fullmatch(value))
    if key in {
        "border-width",
        "border-left-width",
        "border-radius",
        "font-size",
        "width",
        "max-width",
    }:
        return bool(LENGTH.fullmatch(value))
    if key.endswith("font-weight"):
        return value in {
            "normal",
            "bold",
            "100",
            "200",
            "300",
            "400",
            "500",
            "600",
            "700",
            "800",
            "900",
        }
    if key == "text-align":
        return value in {"left", "center", "right"}
    return False
