"""見出し一覧から内部リンクと見出しIDを一括生成する。"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from html import escape

from editor.edit_mode import EditMode
from editor.heading_outline import Heading, HierarchyMode, heading_depth

_ID = re.compile(r"(?<![\w:-])id\s*=\s*([\"'])(.*?)\1", re.IGNORECASE | re.DOTALL)
_WP_HEADING = re.compile(r"<!-- wp:heading(?P<json>\s+\{[^\n]*\})?\s*-->\s*$")
_WP_ANCHOR = re.compile(r'"anchor"\s*:\s*"([^"\\]+)"')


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
    children: list[_Node] = field(default_factory=list)


def build_toc_plan(
    source: str, headings: Sequence[Heading], selected: list[int],
    mode: EditMode, hierarchy: HierarchyMode, insertion_position: int | None = None,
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

    id_counts = Counter(match.group(2) for match in _ID.finditer(source))
    anchor_counts = Counter(_WP_ANCHOR.findall(source))
    used_ids = set(id_counts) | set(anchor_counts)
    base_level = min((heading.level for heading in headings), default=1)
    nodes: list[_Node] = []
    edits: list[TocEdit] = []
    for index in selected:
        heading = headings[index]
        if not (0 <= heading.start_position < heading.end_position <= len(source)):
            raise TocError("見出しの位置が古くなりました。再解析してください。")
        open_end = _opening_tag_end(source, heading.start_position, heading.end_position)
        if open_end != heading.open_tag_end_position:
            raise TocError("見出しの開始タグに引用符付きの > が含まれます。安全のため挿入を停止しました。")
        opening = source[heading.start_position:open_end + 1]
        existing_id = _ID.search(opening)
        if heading.anchor_id != (existing_id.group(2) if existing_id else None):
            raise TocError("見出しのID情報が古くなりました。再解析してください。")
        prefix_start = max(0, heading.start_position - 500)
        comment = _WP_HEADING.search(source[prefix_start:heading.start_position])
        comment_start = prefix_start + comment.start() if comment else None
        attributes: dict[str, object] | None = None
        if mode is EditMode.WORDPRESS and comment is not None:
            try:
                value = json.loads(comment.group("json")) if comment.group("json") else {}
            except json.JSONDecodeError as error:
                raise TocError("見出しブロックのJSONを解析できません。") from error
            if not isinstance(value, dict):
                raise TocError("見出しブロックの属性がJSONオブジェクトではありません。")
            attributes = value
        block_anchor = attributes.get("anchor") if attributes is not None else None
        if block_anchor is not None and (not isinstance(block_anchor, str) or not block_anchor):
            raise TocError("見出しブロックの既存anchorが不正です。")
        if existing_id and block_anchor and existing_id.group(2) != block_anchor:
            raise TocError(f"見出し「{heading.title}」のidとanchorが一致しません。")
        anchor = existing_id.group(2) if existing_id else block_anchor
        if anchor and (id_counts.get(anchor, 0) > 1 or anchor_counts.get(anchor, 0) > 1
                       or not re.fullmatch(r"[^\s\"'<>#]+", anchor)):
            raise TocError(f"見出し「{heading.title}」のIDが重複または不正です。")
        if not anchor:
            candidate = 1
            while f"toc-{candidate}" in used_ids:
                candidate += 1
            anchor = f"toc-{candidate}"
        used_ids.add(anchor)
        if not existing_id:
            edits.append(TocEdit(open_end, open_end, f' id="{escape(anchor, quote=True)}"'))
        if attributes is not None and not block_anchor and comment_start is not None and comment is not None:
            attributes["anchor"] = anchor
            original_comment = comment.group().rstrip()
            new_comment = "<!-- wp:heading " + json.dumps(attributes, ensure_ascii=False, separators=(",", ":")) + " -->"
            edits.append(TocEdit(comment_start, comment_start + len(original_comment), new_comment))
        nodes.append(_Node(heading.title, anchor, heading_depth(heading, hierarchy, base_level=base_level)))

    insertion = (
        _toc_insertion_position(source, headings[selected[0]], mode)
        if insertion_position is None else _blank_line_insertion(source, insertion_position, mode)
    )
    body = '<nav class="regex-pad-toc" aria-label="目次">\n<p>目次</p>\n' + _render_nodes(nodes) + "\n</nav>"
    toc = f"<!-- wp:html -->\n{body}\n<!-- /wp:html -->" if mode is EditMode.WORDPRESS else body
    edits.append(TocEdit(insertion, insertion, toc + "\n\n"))
    return TocPlan(
        toc, tuple(sorted(edits, key=lambda edit: (edit.start, edit.end), reverse=True)),
        tuple((node.title, node.anchor) for node in nodes),
    )


def _blank_line_insertion(source: str, position: int, mode: EditMode) -> int:
    """指定された空行の先頭がWordPressブロックの外にあることを確認する。"""
    if not 0 <= position <= len(source):
        raise TocError("目次の挿入位置が無効です。")
    start = source.rfind("\n", 0, position) + 1
    end = source.find("\n", position)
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
    start = first.start_position
    if mode is EditMode.WORDPRESS:
        prefix = source[max(0, start - 500):start]
        comment = _WP_HEADING.search(prefix)
        if comment is not None:
            start -= len(prefix) - comment.start()
        else:
            raise TocError("最初の掲載見出しが独立したWordPress見出しブロックではありません。")
    line_start = source.rfind("\n", 0, start) + 1
    if source[line_start:start].strip():
        raise TocError("目次を挿入できる見出しブロックの境界がありません。")
    return line_start


def _opening_tag_end(source: str, start: int, end: int) -> int:
    """属性の引用符内を飛ばし、実際の開始タグの終端を返す。"""
    quote = ""
    for position in range(start, end):
        character = source[position]
        if quote:
            if character == quote:
                quote = ""
        elif character in {'"', "'"}:
            quote = character
        elif character == ">":
            return position
    raise TocError("見出しの開始タグを確認できません。")


def _render_nodes(nodes: list[_Node]) -> str:
    """親子関係を保った入れ子のリストを作る。"""
    roots: list[_Node] = []
    stack: list[_Node] = []
    for node in nodes:
        while stack and stack[-1].depth >= node.depth:
            stack.pop()
        (stack[-1].children if stack else roots).append(node)
        stack.append(node)

    def render(items: list[_Node]) -> str:
        lines = ["<ul>"]
        for item in items:
            lines.append(f'<li><a href="#{escape(item.anchor, quote=True)}">{escape(item.title)}</a>')
            if item.children:
                lines.append(render(item.children))
            lines.append("</li>")
        lines.append("</ul>")
        return "\n".join(lines)

    return render(roots)
