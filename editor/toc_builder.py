# pylint: disable=C0301
"""見出し一覧から内部リンクと見出しIDを一括生成する。"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from typing import Any

from editor.edit_mode import EditMode
from editor.frame_layout import wrap_frame_html
from editor.heading_outline import Heading, HierarchyMode, heading_depth

_ID: re.Pattern[str] = re.compile(r"(?<![\w:-])id\s*=\s*([\"'])(.*?)\1", re.IGNORECASE | re.DOTALL)
_WP_HEADING: re.Pattern[str] = re.compile(r"<!-- wp:heading(?P<json>\s+\{[^\n]*\})?\s*-->\s*$")
_WP_ANCHOR: re.Pattern[str] = re.compile(r'"anchor"\s*:\s*"([^"\\]+)"')


class TocError(ValueError):
    """生成前の検査で目次やIDが安全に挿入できない場合。"""


@dataclass(frozen=True)
class TocEdit:
    """元テキストに対する半開区間の置換。"""

    start: int
    end: int
    replacement: str


@dataclass(frozen=True)
class TocPlan:
    """確認表示用HTMLと、1回のUndoで適用する変更群。"""

    preview: str
    edits: tuple[TocEdit, ...]
    anchors: tuple[tuple[str, str], ...]


@dataclass
class _Node:
    title: str
    anchor: str
    depth: int


def build_toc_plan(
    source: str, headings: Sequence[Heading], selected: list[int],
    mode: EditMode, hierarchy: HierarchyMode, insertion_position: int | None = None,
    *, id_mode: str = "sequential", colors: Mapping[str, str] | None = None,
    manual_depths: Mapping[int, int] | None = None,
) -> TocPlan:
    """既存IDを再利用し、選択見出しの目次と不足するIDだけを計画する。"""
    if mode not in {EditMode.WORDPRESS, EditMode.HTML}:
        raise TocError("WordPress HTML または HTML のタブで実行してください。")
    if not selected:
        raise TocError("目次に掲載する見出しを選んでください。")
    if re.search(r"\bclass\s*=\s*['\"][^'\"]*\bregex-pad-toc\b", source, re.IGNORECASE):
        raise TocError("既存の Regex-Pad 目次があります。重複挿入を防ぐため、先に既存目次を確認してください。")
    if selected != sorted(set(selected)) or selected[-1] >= len(headings) or selected[0] < 0:
        raise TocError("見出しの選択が無効です。再解析してください。")

    if id_mode not in {"sequential", "heading"}:
        raise TocError("Invalid TOC ID mode")
    if manual_depths is not None and any(
        index not in selected or not isinstance(depth, int) or not 1 <= depth <= 6
        for index, depth in manual_depths.items()
    ):
        raise TocError("Invalid TOC depth (expected 1–6 for selected headings)")
    if colors is not None and (
        set(colors) - {"background", "text", "link"}
        or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", value) for value in colors.values())
    ):
        raise TocError("Invalid TOC color (expected #RRGGBB)")

    id_counts: Counter[str | Any] = Counter(match.group(2) for match in _ID.finditer(source))
    anchor_counts: Counter[Any] = Counter(_WP_ANCHOR.findall(source))
    used_ids: set[str | Any] = set(id_counts) | set(anchor_counts)
    base_level: int = min((heading.level for heading in headings), default=1)
    nodes: list[_Node] = []
    edits: list[TocEdit] = []
    for index in selected:
        heading: Heading = headings[index]
        if not 0 <= heading.start_position < heading.end_position <= len(source):
            raise TocError("見出しの位置が古くなりました。再解析してください。")
        open_end: int = _opening_tag_end(source, heading.start_position, heading.end_position)
        if open_end != heading.open_tag_end_position:
            raise TocError("見出しの開始タグに引用符付きの > が含まれます。安全のため挿入を停止しました。")
        opening: str = source[heading.start_position:open_end + 1]
        existing_id: re.Match[str] | None = _ID.search(opening)
        if heading.anchor_id != (existing_id.group(2) if existing_id else None):
            raise TocError("見出しのID情報が古くなりました。再解析してください。")
        prefix_start: int = max(0, heading.start_position - 500)
        comment: re.Match[str] | None = _WP_HEADING.search(source[prefix_start:heading.start_position])
        comment_start: int | None = prefix_start + comment.start() if comment else None
        attributes: dict[str, object] | None = None
        if mode is EditMode.WORDPRESS and comment is not None:
            try:
                value = json.loads(comment.group("json")) if comment.group("json") else {}
            except json.JSONDecodeError as error:
                raise TocError("見出しブロックのJSONを解析できません。") from error
            if not isinstance(value, dict):
                raise TocError("見出しブロックの属性がJSONオブジェクトではありません。")
            attributes = value
        block_anchor: object | None = attributes.get("anchor") if attributes is not None else None
        if block_anchor is not None and (not isinstance(block_anchor, str) or not block_anchor):
            raise TocError("見出しブロックの既存anchorが不正です。")
        if existing_id and block_anchor and existing_id.group(2) != block_anchor:
            raise TocError(f"見出し「{heading.title}」のidとanchorが一致しません。")
        anchor: str | Any | None = existing_id.group(2) if existing_id else block_anchor
        if anchor and (id_counts.get(anchor, 0) > 1 or anchor_counts.get(anchor, 0) > 1
                       or not re.fullmatch(r"[^\s\"'<>#]+", anchor)):
            raise TocError(f"見出し「{heading.title}」のIDが重複または不正です。")
        if not anchor:
            if id_mode == "heading":
                slug: str = re.sub(r"[^\w\-]+", "-", heading.title.casefold(), flags=re.UNICODE).strip("-_")
                base: str = f"toc-{slug}" if slug else "toc-section"
                anchor = base
                suffix = 2
                while anchor in used_ids:
                    anchor = f"{base}-{suffix}"
                    suffix += 1
            else:
                candidate = 1
                while f"toc-{candidate}" in used_ids:
                    candidate += 1
                anchor = f"toc-{candidate}"
        used_ids.add(anchor)
        if not existing_id:
            edits.append(TocEdit(open_end, open_end, f' id="{escape(anchor, quote=True)}"'))
        if attributes is not None and not block_anchor and comment_start is not None and comment is not None:
            attributes["anchor"] = anchor
            original_comment: str = comment.group().rstrip()
            new_comment: str = "<!-- wp:heading " + json.dumps(attributes, ensure_ascii=False, separators=(",", ":")) + " -->"
            edits.append(TocEdit(comment_start, comment_start + len(original_comment), new_comment))
        depth: int = (manual_depths or {}).get(index, heading_depth(heading, hierarchy, base_level=base_level))
        nodes.append(_Node(heading.title, anchor, depth))

    insertion: int = (
        _toc_insertion_position(source, headings[selected[0]], mode)
        if insertion_position is None else _blank_line_insertion(source, insertion_position, mode)
    )
    palette: Mapping[str, str] | dict[str, str] = colors or {}
    background = palette.get("background", "#E8F4FC")
    foreground = palette.get("text", "#24445C")
    nav_style = (
        f"color: {foreground}; background-color: {background}; "
        f"border: 1px solid {foreground}; border-left: 4px solid {foreground}; "
        "border-radius: 10px; padding: 14px 16px; margin-left: auto; margin-right: auto; "
        "display: block; width: fit-content; max-width: 100%; box-sizing: border-box; "
        "overflow-wrap: anywhere; "
        "font-weight: bold; line-height: 1.8;"
    )
    nav = f'<nav class="regex-pad-toc" aria-label="目次" style="{nav_style}">'
    body: str = nav + "\n<p>目次</p>\n" + _render_nodes(nodes, palette.get("link")) + "\n</nav>"
    body = wrap_frame_html(body)
    toc: str = f"<!-- wp:html -->\n{body}\n<!-- /wp:html -->" if mode is EditMode.WORDPRESS else body
    edits.append(TocEdit(insertion, insertion, toc + "\n\n"))
    return TocPlan(
        toc, tuple(sorted(edits, key=lambda edit: (edit.start, edit.end), reverse=True)),
        tuple((node.title, node.anchor) for node in nodes),
    )


def _blank_line_insertion(source: str, position: int, mode: EditMode) -> int:
    """指定された空行の先頭がWordPressブロックの外にあることを確認する。"""
    if not 0 <= position <= len(source):
        raise TocError("目次の挿入位置が無効です。")
    start: int = source.rfind("\n", 0, position) + 1
    end: int = source.find("\n", position)
    if end < 0:
        end = len(source)
    if source[start:end].strip():
        raise TocError("目次を挿入する空行を選んでください。")
    if mode is EditMode.WORDPRESS:
        stack: list[str] = []
        for match in re.finditer(r"<!--\s*(/?)wp:([\w/-]+)\b[\s\S]*?-->", source[:start]):
            name = match.group(2).lower()
            if match.group(1):
                if not stack or stack[-1] != name:
                    raise TocError("WordPressブロックの境界を確認できません。")
                stack.pop()
            else:
                stack.append(name)
        if stack:
            raise TocError("WordPressブロック内の空行には目次を挿入できません。")
    return start


def _toc_insertion_position(source: str, first: Heading, mode: EditMode) -> int:
    """最初に掲載する見出しのブロックより前に目次を置く。"""
    start: int = first.start_position
    if mode is EditMode.WORDPRESS:
        prefix: str = source[max(0, start - 500):start]
        comment: re.Match[str] | None = _WP_HEADING.search(prefix)
        if comment is not None:
            start -= len(prefix) - comment.start()
        else:
            raise TocError("最初の掲載見出しが独立したWordPress見出しブロックではありません。")
    line_start: int = source.rfind("\n", 0, start) + 1
    if source[line_start:start].strip():
        raise TocError("目次を挿入できる見出しブロックの境界がありません。")
    return line_start


def _opening_tag_end(source: str, start: int, end: int) -> int:
    """属性の引用符内を飛ばし、実際の開始タグの終端を返す。"""
    quote = ""
    for position in range(start, end):
        character: str = source[position]
        if quote:
            if character == quote:
                quote = ""
        elif character in {'"', "'"}:
            quote: str = character
        elif character == ">":
            return position
    raise TocError("見出しの開始タグを確認できません。")


def _render_nodes(nodes: list[_Node], link_color: str | None = None) -> str:
    """リンクを行ごとに並べ、階層は余白で示す。"""
    base_depth = min(node.depth for node in nodes)
    lines: list[str] = []
    for node in nodes:
        indentation = (node.depth - base_depth) * 1.5
        link_style = f' style="color: {link_color};"' if link_color else ""
        lines.append(
            f'<span style="display: block; padding-left: {indentation:g}em;">'
            f'<a href="#{escape(node.anchor, quote=True)}"{link_style}>'
            f'{escape(node.title)}</a></span>'
        )
    return "\n".join(lines)
