"""マウスを置いたWordPressブロックとHTMLタグの診断ヒントを作る。"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Any

from search.css_lint import lint_inline_style
from search.html_typo_lint import (
    BLOCK_COMMENT_PATTERN,
    HTML_ATTRIBUTE_ASSIGNMENT_PATTERN,
    HtmlTypoLintMessage,
    lint_html_typos,
)

HOVER_CONTEXT_UNITS = 4096
_BARE_KEY = re.compile(r"[A-Za-z_][\w-]*(?=\s*:)")
_UNQUOTED_LENGTH = re.compile(
    r':\s*(-?(?:\d+(?:\.\d+)?|\.\d+)(?:px|em|rem|pt|ch|vw|vh|%))(?=\s*[,}])',
    re.IGNORECASE,
)
_TYPE_KEY = "html_typo_lint.invalid_wordpress_block_attribute_type"
_MISMATCH_KEY = "html_typo_lint.wordpress_block_attribute_html_mismatch"


class _HoverTarget(HTMLParser):
    """限定した周辺のテキストから、対象のタグと所属ブロックを特定する。"""

    CDATA_CONTENT_ELEMENTS = (  # pyright: ignore[reportGeneralTypeIssues]
        "script", "style", "textarea", "title", "xmp", "iframe", "noembed", "noframes",
    )

    def __init__(self, source: str, position: int) -> None:
        """抜粋の先頭を基準とするカーソル位置で解析を始める。"""
        super().__init__()
        self.source = source
        self.position = position
        self.lines = [0, *(match.end() for match in re.finditer("\n", source))]
        self.stack: list[tuple[str, int, re.Match[str]]] = []
        self.block: tuple[str, int, re.Match[str]] | None = None
        self.block_end: int | None = None
        self.tag: tuple[str, list[tuple[str, str | None]]] | None = None

    def _offset(self) -> int:
        """HTMLパーサーの行・列を抜粋内の位置に戻す。"""
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_comment(self, data: str) -> None:
        """WordPressコメントを対応付け、対象ブロックの終点を記録する。"""
        match = BLOCK_COMMENT_PATTERN.fullmatch(f"<!--{data}-->")
        start = self._offset()
        if match is None or not self.source.startswith(match[0], start):
            return
        name = match[2].lower().removeprefix("core/")
        end = start + match.end()
        if match[1]:
            if self.stack and self.stack[-1][0] == name:
                opening = self.stack.pop()
                if opening == self.block:
                    self.block_end = end
            else:
                self.stack.clear()
            return
        opening = (name, start, match)
        if start <= self.position < end:
            self.block = opening
            if match[4]:
                self.block_end = end
        if not match[4]:
            self.stack.append(opening)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """マウスが重なる開始タグと、その時点の所属ブロックを記録する。"""
        raw = self.get_starttag_text()
        start = self._offset()
        if raw and start <= self.position < start + len(raw):
            self.tag = (raw, attrs)
            if self.stack:
                self.block = self.stack[-1]

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """自己終了タグにも開始タグと同じ判定を使う。"""
        self.handle_starttag(tag, attrs)


def _json_example(raw: str, error: json.JSONDecodeError) -> str:
    """引用符の追加だけで解析できる場合に、該当箇所の書き方を示す。"""
    key = _BARE_KEY.match(raw, error.pos)
    length = next(
        (match for match in _UNQUOTED_LENGTH.finditer(raw)
         if match.start(1) <= error.pos < match.end(1)),
        None,
    )
    if key is not None and error.msg.startswith("Expecting property name"):
        start, end = key.span()
        example = json.dumps(key[0], ensure_ascii=False) + ":"
    elif length is not None:
        start, end = length.span(1)
        example = json.dumps(length[1], ensure_ascii=False)
    else:
        return ""
    try:
        json.loads(raw[:start] + json.dumps(raw[start:end], ensure_ascii=False) + raw[end:])
    except (ValueError, RecursionError):
        return ""
    return example


def _block_hints(target: _HoverTarget, css_reference: dict[str, Any] | None) -> list[HtmlTypoLintMessage]:
    """ブロックのJSONを読み、既存の型・整合性の診断からヒントを作る。"""
    if target.block is None:
        return []
    name, start, opening = target.block
    raw = (opening[3] or "").strip()
    if raw:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            example = _json_example(raw, error)
            return [HtmlTypoLintMessage(
                "warning", "diagnostic_hover.json_example" if example else "diagnostic_hover.invalid_json", 1,
                {"line": str(error.lineno), "column": str(error.colno), "example": example},
            )]
        except (ValueError, RecursionError):
            return [HtmlTypoLintMessage("warning", "diagnostic_hover.json_object", 1)]
        if not isinstance(data, dict):
            return [HtmlTypoLintMessage("warning", "diagnostic_hover.json_object", 1)]
    else:
        data = {}

    fragment = target.source[start:target.block_end] if target.block_end is not None else opening[0]
    opening_lines = opening[0].count("\n") + 1
    hints: list[HtmlTypoLintMessage] = []
    try:
        issues = lint_html_typos(fragment, css_reference=css_reference)
    except (ValueError, RecursionError):
        return []
    for issue in issues:
        if issue.line_number > opening_lines:
            continue
        values = issue.values or {}
        if values.get("block") != name:
            continue
        if issue.message_key == _TYPE_KEY:
            attribute = values["attribute"]
            value = data.get(attribute)
            if _is_unquoted_type_example(attribute, values["expected_type"], value):
                example = f"{json.dumps(attribute)}: {value}"
                hints.append(HtmlTypoLintMessage(
                    "warning", "diagnostic_hover.type_example", 1, {**values, "example": example},
                ))
            else:
                hints.append(issue)
        elif issue.message_key == _MISMATCH_KEY:
            key = (
                "diagnostic_hover.mismatch" if values.get("attribute") in {"height", "level", "sizeSlug"}
                else "diagnostic_hover.expected_html"
            )
            hints.append(HtmlTypoLintMessage("warning", key, 1, values))
    return hints


def _is_unquoted_type_example(attribute: str, expected_type: str, value: Any) -> bool:
    """既存の値から引用符を除くことで対応する型になるかを確認する。"""
    if not isinstance(value, str):
        return False
    if expected_type == "boolean":
        return value in {"true", "false"}
    if expected_type != "integer":
        return False
    if attribute in {"level", "headingLevel"}:
        return value in {"1", "2", "3", "4", "5", "6"}
    return re.fullmatch(r"-?(?:0|[1-9][0-9]*)", value) is not None


def _tag_hints(
    tag: tuple[str, list[tuple[str, str | None]]], css_reference: dict[str, Any] | None
) -> list[HtmlTypoLintMessage]:
    """style属性の外側の引用符を確認し、CSS宣言に既存の診断を使う。"""
    raw, attributes = tag
    for match in HTML_ATTRIBUTE_ASSIGNMENT_PATTERN.finditer(raw):
        if (
            match[1].lower() == "style"
            and raw[match.end() - 1] in "\"'"
            and raw[match.end():match.end() + 1] == raw[match.end() - 1]
        ):
            return [HtmlTypoLintMessage(
                "warning", "diagnostic_hover.extra_style_quote", 1,
                {"quote": raw[match.end() - 1]},
            )]
    style = next((value for name, value in attributes if name == "style"), None)
    return [
        HtmlTypoLintMessage(issue.severity, issue.message_key, 1, issue.values)
        for issue in lint_inline_style(style, css_reference=css_reference)
        if issue.severity != "info"
    ] if style else []


def diagnostic_hints_at(
    source: str, position: int, *, css_reference: dict[str, Any] | None = None,
) -> list[HtmlTypoLintMessage]:
    """抜粋内の対象だけを診断し、本文や文法チェック結果を変更せず返す。"""
    target = _HoverTarget(source, position)
    try:
        target.feed(source)
        target.close()
    except (AssertionError, RecursionError, ValueError):
        return []
    hints = _tag_hints(target.tag, css_reference) if target.tag is not None else []
    return hints + _block_hints(target, css_reference)
