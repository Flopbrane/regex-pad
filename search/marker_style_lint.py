"""wp-conv と共通の辞書を使い、Markdown の @@@style を検査します。"""

from __future__ import annotations

import re

from marker_style_spec import MarkerStyleError, parse_marker
from search.editorial_policy_lint import markdown_marker_lint_lines
from search.html_typo_lint import HtmlTypoLintMessage


def lint_marker_styles(source: str) -> list[HtmlTypoLintMessage]:
    """入力中の誤りを行番号と共に返します。コード例は対象外です。"""
    lines = source.splitlines()
    issues: list[HtmlTypoLintMessage] = []
    table_row = re.compile(r"[ \t]*\|.*\|[ \t]*\Z")
    table_divider = re.compile(
        r"[ \t]*\|[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|[ \t]*\Z"
    )
    for number, line in enumerate(markdown_marker_lint_lines(lines), 1):
        stripped = line.strip()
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
                    "marker_style_lint.invalid_style",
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
                        "marker_style_lint.invalid_table_structure",
                        number,
                        {"detail": "@@@TABLE の直後に見出し行と区切り行が必要です。"},
                        "marker_table_structure",
                    )
                )
    return issues
