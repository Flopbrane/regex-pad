"""文書タブのモードと拡張子による自動判定を定義する。"""

from __future__ import annotations

import json
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

from portable_runtime import bundled_base_dir


class EditMode(StrEnum):
    """利用者が選べる編集モードを表す。"""

    AUTO = "auto"
    WORDPRESS = "wordpress"
    HTML = "html"
    CSS = "css"
    MARKDOWN = "markdown"
    JAVASCRIPT = "javascript"
    JSON = "json"
    JSONL = "jsonl"
    TEXT = "text"


HTML_MODES = frozenset({EditMode.WORDPRESS, EditMode.HTML, EditMode.MARKDOWN})
CHECKABLE_MODES = HTML_MODES | {EditMode.CSS, EditMode.JSON}
INSERT_GROUP_BY_MODE = {
    EditMode.WORDPRESS: "tag.group.wordpress_html",
    EditMode.HTML: "tag.group.html",
    EditMode.MARKDOWN: "tag.group.markdown",
    EditMode.JAVASCRIPT: "tag.group.javascript",
}


@lru_cache(maxsize=1)
def javascript_reference() -> dict[str, Any]:
    """同梱のJavaScript基準辞書を読み込む。"""
    path = bundled_base_dir() / "dictionaries" / "standards" / "standard_javascript.json"
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_edit_mode(selected: EditMode, file_path: Path | None) -> EditMode:
    """手動指定を優先し、自動モードでは拡張子から編集モードを選ぶ。"""
    if selected is not EditMode.AUTO:
        return selected
    if file_path is None:
        return EditMode.WORDPRESS
    if file_path.name.lower().endswith((".wp_html", ".wp.html")):
        return EditMode.WORDPRESS
    extension = file_path.suffix.lower()
    if extension in javascript_reference()["extensions"]:
        return EditMode.JAVASCRIPT
    return {
        ".json": EditMode.JSON,
        ".jsonl": EditMode.JSONL, ".ndjson": EditMode.JSONL,
        ".html": EditMode.HTML, ".htm": EditMode.HTML, ".css": EditMode.CSS,
        ".md": EditMode.MARKDOWN, ".markdown": EditMode.MARKDOWN,
    }.get(extension, EditMode.TEXT)
