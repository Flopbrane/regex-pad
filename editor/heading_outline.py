"""Markdown と HTML の見出しを本文を変更せずに抽出する。"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from html import unescape
from typing import Literal

from editor.edit_mode import EditMode

HierarchyMode = Literal["auto", "level", "number"]

_MARKDOWN_HEADING: re.Pattern[str] = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+|$)(.*)$")
_FENCE: re.Pattern[str] = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_CHAPTER: re.Pattern[str] = re.compile(r"^([0-9]+(?:-[0-9]+)*)(?:[.．、]|(?=\s))")
_IGNORED_HTML: re.Pattern[str] = re.compile(
    r"<!--[\s\S]*?-->|<(script|style)\b[^>]*>[\s\S]*?</\1\s*>", re.IGNORECASE,
)
_HTML_HEADING: re.Pattern[str] = re.compile(r"<h([1-6])\b[^>]*>([\s\S]*?)</h\1\s*>", re.IGNORECASE)
_HTML_TAG: re.Pattern[str] = re.compile(r"<[^>]*>")
_HEADING_ID = re.compile(r"(?<![\w:-])id\s*=\s*([\"'])(.*?)\1", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class Heading:
    """見出しの表示情報と元文書上の位置。"""

    title: str
    level: int
    line_number: int
    end_line_number: int
    chapter_number: str | None = None
    start_position: int = 0
    end_position: int = 0
    anchor_id: str | None = None
    open_tag_end_position: int = 0


def parse_headings(source: str, mode: EditMode) -> list[Heading]:
    """指定した編集モードの見出しだけを行番号付きで返す。"""
    if mode is EditMode.MARKDOWN:
        return _parse_markdown(source)
    if mode not in {EditMode.HTML, EditMode.WORDPRESS}:
        return []
    starts: list[int] = [0] + [match.end() for match in re.finditer("\n", source)]
    masked: str = _IGNORED_HTML.sub(
        lambda match: re.sub(r"[^\n]", " ", match.group()), source,
    )
    headings: list[Heading] = []
    for match in _HTML_HEADING.finditer(masked):
        # マスクされたソースはオフセットを保持します。タイトルには元のマークアップを使用してください。
        content: str = re.sub(r"<!--[\s\S]*?-->", "", source[match.start(2):match.end(2)])
        title: str = " ".join(unescape(_HTML_TAG.sub(" ", content)).split())
        if not title:
            continue
        headings.append(Heading(
            title, int(match.group(1)), bisect_right(starts, match.start()),
            bisect_right(starts, match.end() - 1), _chapter_number(title),
            match.start(), match.end(),
            unescape(anchor.group(2)) if (anchor := _HEADING_ID.search(source[match.start():match.start(2)])) else None,
            match.start(2) - 1,
        ))
    return headings


def _parse_markdown(source: str) -> list[Heading]:
    """フェンス内を除外して ATX 見出しを抽出する。"""
    headings: list[Heading] = []
    fence_char = ""
    fence_length = 0
    for line_number, line in enumerate(source.splitlines(), 1):
        fence: re.Match[str] | None = _FENCE.match(line)
        if fence_char:
            if fence and fence.group(1)[0] == fence_char and len(fence.group(1)) >= fence_length:
                fence_char = ""
            continue
        if fence:
            fence_char, fence_length = fence.group(1)[0], len(fence.group(1))
            continue
        match: re.Match[str] | None = _MARKDOWN_HEADING.match(line)
        if match:
            title: str = re.sub(r"[ \t]+#+[ \t]*$", "", match.group(2)).strip()
            if title:
                headings.append(Heading(
                    title, len(match.group(1)), line_number, line_number, _chapter_number(title),
                ))
    return headings


def _chapter_number(title: str) -> str | None:
    match: re.Match[str] | None = _CHAPTER.match(title)
    return match.group(1) if match else None


def heading_depth(heading: Heading, mode: HierarchyMode, *, base_level: int = 1) -> int:
    """見出しレベルと章番号を混同せず、指定方式の深さを返す。"""
    if mode == "level":
        return heading.level
    if mode == "number":
        return heading.chapter_number.count("-") + 1 if heading.chapter_number else 1
    # In automatic mode a plain h2/## is a sibling of a numbered h2/## chapter.
    # Its actual heading level still allows an unnumbered h3 to be a child.
    chapter_depth = heading.chapter_number.count("-") if heading.chapter_number else 0
    return max(1, heading.level - base_level + 1) + chapter_depth
