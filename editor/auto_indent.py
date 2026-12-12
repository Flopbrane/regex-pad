"""Explicit, range-based indentation without rewriting HTML or block attributes."""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from html.parser import HTMLParser

from editor.edit_mode import EditMode
from editor.json_structure import JsonNode, format_json, parse_json_structure
from search.html_typo_lint import BLOCK_COMMENT_PATTERN

SUPPORTED_INDENT_MODES = frozenset({EditMode.JSON, EditMode.JSONL, EditMode.WORDPRESS, EditMode.HTML})
_VOID = frozenset(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'])
_PROTECTED = frozenset(['pre', 'code', 'script', 'style', 'textarea', 'title', 'xmp', 'iframe', 'noembed', 'noframes', 'svg', 'math'])
_RAW_BLOCKS = frozenset({'html', 'code', 'preformatted', 'verse', 'shortcode', 'freeform'})
_TEXT_ELEMENTS = frozenset(['p', 'span', 'a', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'dt', 'dd', 'figcaption', 'caption', 'th', 'td', 'button', 'label', 'legend', 'summary'])


class IndentError(ValueError):
    """A localized UI key and original Python source position."""

    def __init__(self, key: str, position: int = 0, **values: object) -> None:
        super().__init__(key)
        self.key, self.position, self.values = key, position, values


@dataclass(frozen=True)
class IndentEdit:
    start: int
    end: int
    replacement: str


@dataclass(frozen=True)
class _Frame:
    name: str
    depth: int
    position: int
    owner_depth: int


class _HtmlIndentParser(HTMLParser):
    """Share a wrapper's level with its WP owner rather than counting it twice."""

    CDATA_CONTENT_ELEMENTS = (  # pyright: ignore[reportGeneralTypeIssues]
        'script', 'style', 'textarea', 'title', 'xmp', 'iframe', 'noembed', 'noframes',
    )

    def __init__(self, source: str, width: int) -> None:
        super().__init__(convert_charrefs=False)
        self.source, self.width = source, width
        self.lines = [0] + [m.end() for m in re.finditer('\n', source)]
        self.blocks: list[_Frame] = []
        self.tags: list[_Frame] = []
        self.indents: dict[int, IndentEdit] = {}
        self.protected_tag = ''
        self.protected_depth = 0

    def position(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def raw_block(self) -> bool:
        return bool(self.blocks and self.blocks[-1].name in _RAW_BLOCKS)

    def indent(self, position: int, depth: int) -> None:
        line = bisect_right(self.lines, position) - 1
        start = self.lines[line]
        prefix = self.source[start:position]
        if not prefix.strip(' \t'):
            replacement = ' ' * self.width * depth
            if prefix != replacement:
                self.indents[start] = IndentEdit(start, position, replacement)

    def handle_comment(self, data: str) -> None:
        if self.protected_tag:
            if self.protected_tag in _TEXT_ELEMENTS and re.match(r'\s*/?\s*wp:', data):
                raise IndentError('indent.html_boundary', self.position())
            return
        token = f'<!--{data}-->'
        match = BLOCK_COMMENT_PATTERN.fullmatch(token)
        is_closing_raw = bool(match and match[1] and self.blocks and
                              match[2].removeprefix('core/') == self.blocks[-1].name)
        if self.raw_block() and not is_closing_raw:
            return
        position = self.position()
        if not match:
            if re.match(r'\s*/?\s*wp:', data):
                raise IndentError('indent.block_invalid', position)
            return
        name = match[2].removeprefix('core/')
        closing, single = bool(match[1]), bool(match[4])
        if match[3] and match[3].strip():
            try:
                parsed = parse_json_structure(match[3].strip())
                if parsed.root.kind != 'object' or closing:
                    raise ValueError('object required')
            except (ValueError, RecursionError) as error:
                raise IndentError('indent.block_json', position, name=name) from error
        if closing:
            if single or not self.blocks or self.blocks[-1].name != name:
                raise IndentError('indent.block_mismatch', position, name=name)
            frame = self.blocks.pop()
            if len(self.tags) != frame.owner_depth:
                raise IndentError('indent.html_boundary', position)
            self.indent(position, frame.depth)
        else:
            depth = max(self.blocks[-1].depth + 1 if self.blocks else 0,
                        self.tags[-1].depth + 1 if self.tags else 0)
            self.indent(position, depth)
            if not single:
                if len(self.blocks) >= 100:
                    raise IndentError('indent.limit', position)
                self.blocks.append(_Frame(name, depth, position, len(self.tags)))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.raw_block():
            return
        if self.protected_tag:
            if tag == self.protected_tag:
                self.protected_depth += 1
            return
        protected_style = any(
            name == 'style' and value and re.search(r'white-space\s*:\s*(?:pre|break-spaces)', value, re.IGNORECASE)
            for name, value in attrs
        )
        if tag in _PROTECTED or protected_style:
            self.protected_tag, self.protected_depth = tag, 1
            return
        position = self.position()
        depth = max(self.blocks[-1].depth if self.blocks else 0,
                    self.tags[-1].depth + 1 if self.tags else 0)
        self.indent(position, depth)
        if tag in _TEXT_ELEMENTS:
            self.protected_tag, self.protected_depth = tag, 1
            return
        if tag not in _VOID:
            if len(self.tags) >= 100:
                raise IndentError('indent.limit', position)
            self.tags.append(_Frame(tag, depth, position, len(self.blocks)))

    def handle_endtag(self, tag: str) -> None:
        if self.raw_block():
            return
        if self.protected_tag:
            if tag == self.protected_tag:
                self.protected_depth -= 1
                if not self.protected_depth:
                    self.protected_tag = ''
            return
        position = self.position()
        if not self.tags or self.tags[-1].name != tag:
            raise IndentError('indent.html_mismatch', position, name=tag)
        frame = self.tags.pop()
        if frame.owner_depth != len(self.blocks):
            raise IndentError('indent.html_boundary', position)
        self.indent(position, frame.depth)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.raw_block() or self.protected_tag or tag in _PROTECTED:
            return
        self.indent(self.position(), max(self.blocks[-1].depth if self.blocks else 0,
                                        self.tags[-1].depth + 1 if self.tags else 0))

    def handle_data(self, data: str) -> None:
        if not self.protected_tag and not self.raw_block():
            remainder = self.source[self.position():]
            if re.match(r'<(?:!--|/?[A-Za-z])', remainder):
                raise IndentError('indent.incomplete', self.position())

    def finish(self) -> list[IndentEdit]:
        try:
            self.feed(self.source)
            self.close()
        except IndentError:
            raise
        except (ValueError, AssertionError) as error:
            raise IndentError('indent.incomplete', self.position()) from error
        if self.rawdata.strip():
            raise IndentError('indent.incomplete', len(self.source) - len(self.rawdata))
        if self.protected_tag:
            raise IndentError('indent.incomplete', len(self.source))
        if self.blocks:
            raise IndentError('indent.block_unclosed', self.blocks[-1].position, name=self.blocks[-1].name)
        if self.tags:
            raise IndentError('indent.html_unclosed', self.tags[-1].position, name=self.tags[-1].name)
        return sorted(self.indents.values(), key=lambda item: item.start)


def indentation_edits(
    source: str, mode: EditMode, width: int = 2, selection: tuple[int, int] | None = None,
) -> list[IndentEdit]:
    """Validate the full document before producing any edits, including selections."""
    if mode not in SUPPORTED_INDENT_MODES:
        raise IndentError('indent.unsupported')
    if not 1 <= width <= 8:
        raise IndentError('indent.width_error')
    if len(source) > 1_000_000:
        raise IndentError('indent.limit')
    if mode is EditMode.JSONL:
        return _jsonl_edits(source, selection)
    if mode is EditMode.JSON:
        try:
            parsed = parse_json_structure(source)
        except ValueError as error:
            raise IndentError('indent.json_error', getattr(error, 'pos', 0), detail=str(error)) from error
        if parsed.duplicates:
            raise IndentError('indent.duplicate')
        node, depth = parsed.root, 0
        if selection is not None:
            start, end = selection
            while start < end and source[start].isspace():
                start += 1
            while end > start and source[end - 1].isspace():
                end -= 1

            def find(current: JsonNode, level: int) -> tuple[JsonNode, int] | None:
                if current.start == start and current.end == end:
                    return current, level
                for child in current.children:
                    if child.start <= start and child.end >= end:
                        return find(child, level + 1)
                return None

            found = find(node, 0)
            if found is None:
                raise IndentError('indent.json_selection', start)
            node, depth = found
        replacement = format_json(source, node, depth, width)
        if '\r\n' in source:
            replacement = replacement.replace('\n', '\r\n')
        edit_start = node.start
        line_start = source.rfind('\n', 0, node.start) + 1
        if not source[line_start:node.start].strip(' \t') and (selection is None or selection[0] <= line_start):
            edit_start = line_start
            replacement = ' ' * depth * width + replacement
        return [] if replacement == source[edit_start:node.end] else [IndentEdit(edit_start, node.end, replacement)]
    edits = _HtmlIndentParser(source, width).finish()
    if selection is not None:
        start, end = selection
        # Whole selected lines only; a mid-line selection must not alter its prefix.
        edits = [edit for edit in edits if start <= edit.start and edit.end <= end and edit.start < end]
    return edits


def _inline_json(source: str) -> str:
    # The caller has validated syntax; keep every string escape and number token.
    tokens = re.finditer(r'"(?:[^"\\]|\\.)*"|[^\s"{},:\[\]]+|[{},:\[\]]', source)
    return ''.join(token[0] + (' ' if token[0] in {':', ','} else '') for token in tokens)


def _jsonl_edits(source: str, selection: tuple[int, int] | None) -> list[IndentEdit]:
    edits: list[IndentEdit] = []
    position = 0
    for number, match in enumerate(re.finditer(r'[^\n]+(?:\n|$)|\n', source)):
        if number >= 20_000:
            raise IndentError('indent.limit', position)
        line = match[0]
        content = line.rstrip('\r\n')
        try:
            if not content.strip():
                raise ValueError('Blank JSONL record')
            parsed = parse_json_structure(content)
            if parsed.duplicates:
                raise IndentError('indent.duplicate', position)
        except ValueError as error:
            if isinstance(error, IndentError):
                raise
            raise IndentError('indent.json_error', position + getattr(error, 'pos', 0), detail=str(error)) from error
        replacement = _inline_json(content)
        if replacement != content and (selection is None or selection[0] <= position and position + len(content) <= selection[1]):
            edits.append(IndentEdit(position, position + len(content), replacement))
        position += len(line)
    if not source:
        raise IndentError('indent.json_error', detail='Empty JSONL document')
    return edits
