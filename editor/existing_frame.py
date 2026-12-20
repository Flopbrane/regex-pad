"""Locate an existing frame and plan source edits without serializing its body."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html import unescape
from html.parser import HTMLParser

from editor.edit_mode import EditMode
from editor.frame_designer import (
    DEFAULT_FIELDS,
    SIDES,
    FrameDesign,
    FrameError,
    frame_preset,
    valid_field,
)
from editor.frame_style_edit import FrameStyle
from marker_style_spec import MarkerStyleError, parse_marker, schema

_ATTRIBUTE = re.compile(r"""\s+([^\s/=>"'<`]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"'<`=]+)))?""")
_MARKER = re.compile(r'@@@([A-Z]+)(?:\(style="([^"]*)"\))?')
_ROLE = re.compile(r"@@@(BOX|INFO|IMPORTANT|ADVICE|CAUTION|WARNING)\b")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_FRAME_DECLARATION = re.compile(r"border(?:-|$)|padding(?:-|$)|background(?:-|$)")
_FRAME_TAGS = frozenset({"div", "nav", "pre", "section", "article", "aside", "figure", "blockquote"})
_WP_BLOCK = re.compile(r"\s*(/?)wp:([\w/-]+)(?=\s|/|$)")


@dataclass(frozen=True)
class FrameEdit:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class _StyleSite:
    start: int
    end: int
    style: FrameStyle
    prefix: str = ""
    suffix: str = ""

    def edit(self, changes: dict[str, str]) -> FrameEdit | None:
        if not changes:
            return None
        value = self.style.render(changes)
        if value == self.style.raw:
            return None
        return FrameEdit(self.start, self.end, self.prefix + value + self.suffix)

    def css_after(self, edits: tuple[FrameEdit, ...]) -> str:
        edit = next((edit for edit in edits if (edit.start, edit.end) == (self.start, self.end)), None)
        value = edit.text.removeprefix(self.prefix).removesuffix(self.suffix) if edit is not None else self.style.raw
        return unescape(value) if self.style.quote else value


@dataclass(frozen=True)
class ExistingFrame:
    start: int
    end: int
    body: str
    design: FrameDesign
    inner: _StyleSite
    outer: _StyleSite | None = None
    role: str = ""
    marker_end: int = 0

    def css_after(self, edits: tuple[FrameEdit, ...]) -> str:
        inner = self.inner.css_after(edits)
        if self.outer is not None:
            return f"/* Outer */\n{self.outer.css_after(edits)}\n\n/* Inner */\n{inner}"
        return inner

    def edits(self, source: str, updated: FrameDesign) -> tuple[FrameEdit, ...]:
        updated.validate()
        changes = {
            key: updated.fields.get(key, "")
            for key in DEFAULT_FIELDS
            if updated.fields.get(key, "") != self.design.fields.get(key, "")
        }
        if self.role:
            markup_changes = self._marker_changes(updated, changes)
            edit = self.inner.edit(markup_changes)
            if edit is None:
                return ()
            opening = source[self.start:edit.start] + edit.text + source[edit.end:self.marker_end]
            try:
                parse_marker(opening)
            except MarkerStyleError as error:
                raise FrameError("markdown_style") from error
            return (edit,)
        for side, before, after in zip(SIDES, self.design.borders, updated.borders, strict=True):
            if before.width != after.width:
                changes[f"border-{side}-width"] = f"{after.width:g}px"
            if before.color != after.color:
                changes[f"border-{side}-color"] = after.color
            if before.style != after.style:
                changes[f"border-{side}-style"] = after.style
        outer_changes: dict[str, str] = {}
        if self.outer is not None:
            if "margin" in changes:
                outer_changes["margin"] = changes.pop("margin")
            if updated.alignment != self.design.alignment:
                display = updated.fields.get("display") or self.inner.style.properties().get("display")
                if display not in {"inline-block", "inline-grid", "inline-flex", "inline"}:
                    raise FrameError("existing_alignment")
                outer_changes["text-align"] = updated.alignment
        elif updated.alignment != self.design.alignment:
            raise FrameError("existing_alignment")
        edits = (self.outer.edit(outer_changes) if self.outer is not None else None, self.inner.edit(changes))
        return tuple(edit for edit in edits if edit is not None)

    def _marker_changes(self, updated: FrameDesign, changes: dict[str, str]) -> dict[str, str]:
        base, right, bottom, left = updated.borders
        if (base != right or base != bottom or base.style != left.style or base.color != left.color
                or updated.alignment != self.design.alignment
                or not changes.keys() <= set(schema()["role_properties"])):
            raise FrameError("markdown_style")
        original, _, _, original_left = self.design.borders
        for name, before, after in (
            ("border-width", original.width, base.width),
            ("border-left-width", original_left.width, left.width),
        ):
            if before != after:
                changes[name] = f"{after:g}px"
        if original.style != base.style:
            changes["border-style"] = base.style
        if original.color != base.color:
            changes["border-color"] = base.color
        return changes


@dataclass(frozen=True)
class _FrameElement:
    tag: str
    start: int
    opening: str
    parent: int | None
    closing: int
    end: int
    core_block: bool

    @property
    def body_start(self) -> int:
        return self.start + len(self.opening)

    def style_site(self) -> _StyleSite:
        position = len(self.tag) + 1
        site: _StyleSite | None = None
        while match := _ATTRIBUTE.match(self.opening, position):
            position = match.end()
            if match[1].lower() != "style":
                continue
            if site is not None or (match[2] is None and match[3] is None):
                raise FrameError("existing_style")
            group = 2 if match[2] is not None else 3
            site = _StyleSite(
                self.start + match.start(group), self.start + match.end(group),
                FrameStyle(match[group], '"' if group == 2 else "'"),
            )
        if self.opening[position:].strip() != ">":
            raise FrameError("existing_style")
        return site or _StyleSite(self.body_start - 1, self.body_start - 1, FrameStyle("", '"'), ' style="', '"')


class _FrameScanner(HTMLParser):
    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0, *(match.end() for match in re.finditer("\n", source))]
        self.blocks: list[tuple[str, int]] = []
        self.pending: list[tuple[str, int, str, int | None, tuple[tuple[str, int], ...]]] = []
        self.elements: list[_FrameElement] = []

    def _position(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"textarea", "title", "xmp", "iframe", "noembed", "noframes", "plaintext"}:
            self.set_cdata_mode(tag)
        if tag in _FRAME_TAGS:
            self.pending.append((
                tag, self._position(), self.get_starttag_text() or "",
                self.pending[-1][1] if self.pending else None,
                tuple(self.blocks),
            ))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        pass

    def handle_endtag(self, tag: str) -> None:
        if tag not in _FRAME_TAGS or not self.pending:
            return
        if self.pending[-1][0] != tag:
            self.pending.clear()
            return
        closing = self._position()
        end = self.source.find(">", closing) + 1
        if end:
            tag, start, opening, parent, blocks = self.pending.pop()
            if blocks == tuple(self.blocks):
                core_block = bool(blocks and blocks[-1][0] != "html")
                self.elements.append(_FrameElement(tag, start, opening, parent, closing, end, core_block))

    def handle_comment(self, data: str) -> None:
        if match := _WP_BLOCK.match(data):
            closing, name = match.groups()
            if closing and self.blocks and self.blocks[-1][0] == name:
                self.blocks.pop()
            elif not closing and not data.rstrip().endswith("/"):
                self.blocks.append((name, self._position()))


def find_existing_frame(source: str, start: int, end: int, mode: EditMode) -> ExistingFrame | None:
    """A selection must name an entire frame or its opening tag."""
    if start != end:
        selected = source[start:end]
        start += len(selected) - len(selected.lstrip())
        end -= len(selected) - len(selected.rstrip())
        if start >= end:
            return None
    if mode == EditMode.MARKDOWN:
        return _find_marker(source, start, end)
    scanner = _FrameScanner(source)
    try:
        scanner.feed(source)
        scanner.close()
    except AssertionError as error:
        raise FrameError("existing_style") from error
    elements = {element.start: element for element in scanner.elements}
    if start == end:
        choices = (element for element in scanner.elements if element.start <= start < element.end)
        candidates = sorted(choices, key=lambda item: item.start, reverse=True)
    else:
        candidates = [element for element in scanner.elements if _selected_element(source, element, start, end)]
    fallback: ExistingFrame | None = None
    for element in candidates:
        if element.core_block:
            raise FrameError("existing_core")
        inner = element.style_site()
        parent = elements.get(element.parent) if element.parent is not None else None
        outer = _container(source, parent, element) if parent is not None and start == end else None
        root = parent if outer is not None and parent is not None else element
        if outer is None:
            for child in scanner.elements:
                if child.parent == element.start and (site := _container(source, element, child)) is not None:
                    element, inner, outer = child, child.style_site(), site
                    break
        values = inner.style.properties()
        fields = {key: value for key, value in values.items()
                  if key in DEFAULT_FIELDS and valid_field(key, value)}
        alignment = "left"
        if outer is not None:
            outside = outer.style.properties()
            fields.pop("margin", None)
            if "margin" in outside and valid_field("margin", outside["margin"]):
                fields["margin"] = outside["margin"]
            alignment = outside["text-align"]
        design = FrameDesign(tuple(inner.style.border(side) for side in SIDES), fields, alignment)
        frame = ExistingFrame(root.start, root.end, source[element.body_start:element.closing], design, inner, outer)
        if (start != end or outer is not None or element.tag in {"nav", "pre"}
                or any(_FRAME_DECLARATION.match(key) for key in values)):
            return frame
        if fallback is None and values:
            fallback = frame
    return fallback


def _selected_element(source: str, element: _FrameElement, start: int, end: int) -> bool:
    if element.start == start and end in {element.end, element.body_start}:
        return True
    return (start < element.start and end > element.end
            and re.fullmatch(r"<!--\s*wp:html\s*-->\s*", source[start:element.start]) is not None
            and re.fullmatch(r"\s*<!--\s*/wp:html\s*-->", source[element.end:end]) is not None)


def _container(source: str, outer: _FrameElement, inner: _FrameElement) -> _StyleSite | None:
    if (outer.tag != "div" or inner.tag != "div" or outer.core_block != inner.core_block
            or source[outer.body_start:inner.start].strip() or source[inner.end:outer.closing].strip()
            or inner.end > outer.closing):
        return None
    site = outer.style_site()
    values = site.style.properties()
    if (values.keys() <= {"text-align", "margin"} and values.get("text-align") in {"left", "center", "right"}
            and any(_FRAME_DECLARATION.match(key) for key in inner.style_site().style.properties())):
        return site
    return None


def _find_marker(source: str, start: int, end: int) -> ExistingFrame | None:
    offset = 0
    fence = ""
    raw_html = False
    nested = False
    pending: tuple[int, int, str] | None = None
    for line in source.splitlines(keepends=True):
        line_start = offset
        offset += len(line)
        stripped = line.strip()
        candidate = _FENCE.fullmatch(line.rstrip("\r\n"))
        if fence:
            if candidate and candidate[1].startswith(fence) and not candidate[2].strip():
                fence = ""
            continue
        if candidate and not raw_html:
            fence = candidate[1]
            continue
        if stripped.startswith(":::") and pending is None:
            raw_html = not raw_html
        if raw_html:
            continue
        if line.startswith(("    ", "\t")):
            continue
        if _ROLE.match(stripped):
            if pending is not None:
                nested = True
            else:
                pending = (line_start + len(line) - len(line.lstrip()), offset, stripped)
        elif pending is not None and stripped.startswith("@@@END"):
            marker_start, body_start, opening = pending
            closing_end = line_start + len(line.rstrip())
            marker_end = marker_start + len(opening)
            if (start == end and marker_start <= start <= closing_end
                    or start == marker_start and end in {closing_end, marker_end}):
                if nested:
                    raise FrameError("existing_style")
                return _marker_frame(source, marker_start, body_start, line_start, closing_end, opening, stripped)
            pending = None
            nested = False
    if pending is not None and pending[0] <= start:
        raise FrameError("existing_style")
    return None


def _marker_frame(
    source: str, start: int, body_start: int, closing: int, end: int, opening: str, closing_line: str,
) -> ExistingFrame:
    try:
        parsed = parse_marker(opening)
        close = parse_marker(closing_line)
    except MarkerStyleError as error:
        raise FrameError("existing_style") from error
    match = _MARKER.fullmatch(opening)
    if parsed is None or match is None or close != ("END", {}):
        raise FrameError("existing_style")
    role, styles = parsed
    defaults = frame_preset(markdown=True)
    fields = defaults.fields | {key: value for key, value in styles.items() if key in DEFAULT_FIELDS}
    shared = defaults.borders[0]
    shared = replace(shared, width=_marker_width(styles.get("border-width"), 1),
                     style=styles.get("border-style", shared.style), color=styles.get("border-color", shared.color))
    left = replace(shared, width=_marker_width(styles.get("border-left-width"), 4))
    design = FrameDesign((shared, shared, shared, left), fields)
    if match[2] is None:
        site = _StyleSite(start + len(opening), start + len(opening), FrameStyle(""), '(style="', '")')
    else:
        site = _StyleSite(start + match.start(2), start + match.end(2), FrameStyle(match[2]))
    return ExistingFrame(start, end, source[body_start:closing], design, site, role=role,
                         marker_end=start + len(opening))


def _marker_width(value: str | None, default: float) -> float:
    return min(float(value.removesuffix("px")), 9999) if value is not None and (value.endswith("px") or value == "0") else default
