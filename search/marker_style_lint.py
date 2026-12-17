"""wp-conv と共通の辞書を使い、Markdown の @@@style を検査します。"""

from __future__ import annotations

import re

from marker_style_spec import MarkerStyleError, parse_marker
from search.editorial_policy_lint import (
    _without_markdown_code,
    markdown_html_example_lines,
)
from search.html_typo_lint import HtmlTypoLintMessage


def lint_marker_styles(source: str) -> list[HtmlTypoLintMessage]:
    """入力中の誤りを行番号と共に返します。コード例は対象外です。"""
    lines = source.splitlines()
    issues: list[HtmlTypoLintMessage] = []
    in_layout = False
    in_comment = False
    table_row = re.compile(r"[ \t]*\|.*\|[ \t]*\Z")
    table_divider = re.compile(
        r"[ \t]*\|[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|[ \t]*\Z"
    )
    masked_lines = _without_markdown_code(lines)
    html_example_lines = markdown_html_example_lines(masked_lines)
    for number, line in enumerate(masked_lines, 1):
        if number in html_example_lines:
            continue
        stripped = line.strip()
        if "<!--" in stripped:
            in_comment = True
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith(":::"):
            in_layout = not in_layout
        if in_layout:
            continue
        # Markdown の字下げコードは4スペース以上またはタブで始まる。
        # 有効なマーカーは行頭から3スペース以内に限定する。
        if not re.match(r" {0,3}@@@", line) or stripped == "@@@":
            continue
        try:
            parsed = parse_marker(stripped)
        except MarkerStyleError as error:
            issues.append(
                HtmlTypoLintMessage(
                    "error",
                    "@@@ の装飾指定が不正です",
                    number,
                    {"detail": str(error)},
                    "marker_style",
                )
            )
            continue
        if parsed and parsed[0] == "TABLE":
            next_lines = iter(lines[number:])
            first = next((part for part in next_lines if part.strip()), "")
            second = next(next_lines, "")
            if not table_row.fullmatch(first) or not table_divider.fullmatch(second):
                issues.append(
                    HtmlTypoLintMessage(
                        "error",
                        "@@@TABLE の表構造が不正です",
                        number,
                        {"detail": "@@@TABLE の直後に見出し行と区切り行が必要です。"},
                        "marker_table_structure",
                    )
                )
    return issues
