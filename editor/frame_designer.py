"""Frame settings, portable presets, and safe insertion for HTML and Markdown."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace
from html import escape
from html.parser import HTMLParser

from editor.edit_mode import EditMode
from editor.frame_layout import frame_outer_style
from marker_style_spec import parse_marker

SIDES = ("top", "right", "bottom", "left")
BORDER_STYLES = ("none", "solid", "dashed", "dotted", "double")
FIELD_CHOICES = {
    "display": ("", "inline-block", "block", "flex", "inline-flex", "grid", "inline-grid"),
    "box-sizing": ("", "border-box", "content-box"),
    "overflow-wrap": ("", "anywhere", "normal", "break-word"),
    "white-space": ("", "normal", "pre", "pre-wrap", "pre-line", "nowrap"),
    "overflow": ("", "visible", "hidden", "auto", "scroll"),
    "overflow-x": ("", "visible", "hidden", "auto", "scroll", "clip"),
    "overflow-y": ("", "visible", "hidden", "auto", "scroll", "clip"),
    "flex-wrap": ("", "nowrap", "wrap", "wrap-reverse"),
    "justify-content": ("", "normal", "start", "end", "center", "flex-start", "flex-end",
                        "space-between", "space-around", "space-evenly"),
    "align-items": ("", "normal", "stretch", "start", "end", "center", "flex-start", "flex-end", "baseline"),
    "text-align": ("", "left", "center", "right", "justify"),
    "font-weight": ("", "normal", "bold", *map(str, range(100, 901, 100))),
    "font-style": ("", "normal", "italic", "oblique"),
    "text-decoration-line": ("", "none", "underline", "line-through"),
}
DEFAULT_FIELDS = {
    "background-color": "#E8F4FC", "color": "#2A4B65",
    "border-radius": "8px", "padding": "16px 20px", "margin": "1.5em 0",
    "display": "inline-block", "width": "", "max-width": "100%", "min-width": "",
    "height": "", "max-height": "", "min-height": "", "box-sizing": "border-box",
    "overflow-wrap": "anywhere", "white-space": "", "overflow": "",
    "overflow-x": "", "overflow-y": "", "gap": "", "flex-wrap": "",
    "justify-content": "", "align-items": "", "tab-size": "",
    "text-align": "left", "font-size": "", "font-weight": "", "font-style": "",
    "line-height": "", "letter-spacing": "", "font-family": "", "text-decoration-line": "",
}
_NUMBER = r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_LENGTH = rf"(?:0|{_NUMBER}(?:px|em|rem|%))"
_COLOR = re.compile(r"#[0-9a-fA-F]{6}|transparent", re.IGNORECASE)
_FAMILY = re.compile(r"[\w -]+(?:,\s*[\w -]+)*")
_WP_COMMENT = re.compile(r"\s*(/?)wp:([a-zA-Z0-9_/-]+)(?:\s|/|$)")
_VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input",
                   "link", "meta", "param", "source", "track", "wbr"})
_FRAME_PARENTS = frozenset({"div", "main", "section", "article", "aside"})
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


class FrameError(ValueError):
    """An invalid design field or insertion context."""


def valid_field(name: str, value: str) -> bool:
    if not value:
        return True
    if name in FIELD_CHOICES:
        return value in FIELD_CHOICES[name]
    if name in {"color", "background-color"}:
        return bool(_COLOR.fullmatch(value))
    if name in {"margin", "padding", "border-radius"}:
        pattern = rf"(?:auto|-?{_LENGTH})" if name == "margin" else _LENGTH
        return 1 <= len(value.split()) <= 4 and all(re.fullmatch(pattern, item) for item in value.split())
    if name == "gap":
        return 1 <= len(value.split()) <= 2 and all(
            item == "normal" or re.fullmatch(_LENGTH, item) for item in value.split()
        )
    if name == "tab-size":
        return bool(re.fullmatch(rf"{_NUMBER}|(?:{_NUMBER})(?:px|em|rem)", value))
    if name == "font-family":
        return bool(_FAMILY.fullmatch(value))
    if name == "letter-spacing":
        return value == "normal" or bool(re.fullmatch(rf"-?(?:0|{_NUMBER}(?:px|em|rem))", value))
    if name == "line-height":
        return value == "normal" or bool(re.fullmatch(rf"{_NUMBER}|{_LENGTH}", value))
    if name == "font-size":
        return value == "inherit" or bool(re.fullmatch(_LENGTH, value))
    return value in {"auto", "fit-content", "min-content", "max-content"} or bool(re.fullmatch(_LENGTH, value))


@dataclass(frozen=True)
class FrameBorder:
    width: float = 1
    style: str = "solid"
    color: str = "#999999"

    def css(self) -> str:
        return f"{self.width:g}px {self.style} {self.color}"


@dataclass(frozen=True)
class FrameDesign:
    borders: tuple[FrameBorder, ...]
    fields: dict[str, str]
    alignment: str = "left"

    def validate(self) -> None:
        if self.alignment not in {"left", "center", "right"} or len(self.borders) != 4:
            raise FrameError("preset")
        for border in self.borders:
            if (type(border.width) not in {int, float} or not 0 <= border.width <= 9999
                    or border.style not in BORDER_STYLES
                    or not isinstance(border.color, str) or not _COLOR.fullmatch(border.color)):
                raise FrameError("border")
        for name, value in self.fields.items():
            if name not in DEFAULT_FIELDS or not isinstance(value, str) or not valid_field(name, value):
                raise FrameError(name)

    def update_borders(self, side: int | None, **changes: str | float) -> FrameDesign:
        borders = tuple(
            replace(border, **changes) if side is None or index == side else border
            for index, border in enumerate(self.borders)
        )
        return replace(self, borders=borders)

    def css(self) -> tuple[str, str]:
        fields = dict(self.fields)
        outer = frame_outer_style(self.alignment, fields.pop("margin", "") or "0")
        if fields.get("display") in {"block", "flex", "grid"} and self.alignment != "left":
            fields.setdefault("width", "")
            fields["width"] = fields["width"] or "fit-content"
            fields["margin-left"] = "auto"
            fields["margin-right"] = "auto" if self.alignment == "center" else "0"
        base = self.borders[0]
        border_fields = {"border": base.css()}
        border_fields.update({
            f"border-{side}": border.css()
            for side, border in zip(SIDES, self.borders, strict=True) if border != base
        })
        inner = "; ".join(f"{key}: {value}" for key, value in (border_fields | fields).items() if value)
        return outer, inner + ";"

    def html(self, body: str) -> str:
        outer, inner = (escape(value, quote=True) for value in self.css())
        return f'<div style="{outer}">\n<div style="{inner}">\n{body}\n</div>\n</div>'

    def markdown(self, body: str, role: str = "BOX") -> str:
        base, right, bottom, left = self.borders
        if (base != right or base != bottom or base.style != left.style or base.color != left.color
                or self.alignment != "left"):
            raise FrameError("markdown_style")
        fields = {key: value for key, value in self.fields.items() if value}
        defaults = {"display": "block", "box-sizing": "border-box", "overflow-wrap": "anywhere"}
        for key, value in defaults.items():
            if fields.get(key) == value:
                del fields[key]
        fields.update({
            "border-width": f"{base.width:g}px", "border-left-width": f"{left.width:g}px",
            "border-style": base.style, "border-color": base.color,
        })
        opening = f'@@@{role}(style="' + ";".join(f"{key}:{value}" for key, value in fields.items()) + '")'
        try:
            parse_marker(opening)
        except ValueError as error:
            raise FrameError("markdown_style") from error
        return opening + "\n" + body + ("" if body.endswith("\n") else "\n") + "@@@END"

    def to_json(self) -> str:
        self.validate()
        return json.dumps({"schema_version": 1, **asdict(self)}, ensure_ascii=False, indent=2) + "\n"

    @classmethod
    def from_json(cls, data: str) -> FrameDesign:
        try:
            raw = json.loads(data)
            if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
                raise FrameError("preset")
            borders = tuple(FrameBorder(**item) for item in raw["borders"])
            design = cls(borders, dict(raw["fields"]), raw["alignment"])
            design.validate()
        except (TypeError, KeyError, ValueError) as error:
            raise FrameError("preset") from error
        return design


def wp_html(html: str) -> str:
    return f"<!-- wp:html -->\n{html}\n<!-- /wp:html -->"


def frame_preset(name: str = "standard", *, markdown: bool = False) -> FrameDesign:
    fields = dict(DEFAULT_FIELDS)
    if markdown:
        fields.update({"display": "block", "width": "fit-content", "font-weight": "bold", "line-height": "1.8"})
    standard = FrameDesign((FrameBorder(),) * 4, fields)
    if name == "accent":
        return standard.update_borders(3, width=5, color="#999999")
    if name == "lines":
        return standard.update_borders(1, style="none").update_borders(3, style="none")
    if name == "heading":
        return replace(standard, fields=standard.fields | {"font-weight": "bold", "padding": "8px 16px"})
    return standard


class _HtmlContext(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.tags: list[str] = []
        self.blocks: list[str] = []
        self.valid = True
        self.protected_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _VOID:
            self.tags.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _VOID:
            self.valid = False

    def handle_endtag(self, tag: str) -> None:
        if len(self.tags) <= self.protected_depth:
            self.valid = False
        else:
            self._pop(self.tags, tag)

    def handle_comment(self, data: str) -> None:
        if match := _WP_COMMENT.match(data):
            closing, name = match.groups()
            if closing:
                self._pop(self.blocks, name)
            elif not data.rstrip().endswith("/"):
                self.blocks.append(name)

    def _pop(self, stack: list[str], name: str) -> None:
        if stack and stack[-1] == name:
            stack.pop()
        else:
            self.valid = False

    def at_boundary(self) -> bool:
        return self.valid and not self.rawdata and all(tag in _FRAME_PARENTS for tag in self.tags)


def _markdown_plain(source: str, *, allow_regions: bool) -> bool:
    fence = ""
    region = ""
    for line in source.splitlines():
        stripped = line.strip()
        match = _FENCE.fullmatch(line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = ""
        elif match and region != "html":
            fence = match[1]
        elif stripped == ":::html":
            if not allow_regions:
                return False
            region = "html"
        elif region == "html" and stripped == ":::":
            region = ""
        elif region != "html" and stripped.startswith("@@@"):
            if not allow_regions:
                return False
            if stripped.startswith("@@@END"):
                region = ""
            elif re.match(r"@@@(?:BOX|INFO|IMPORTANT|ADVICE|CAUTION|WARNING)\b", stripped):
                region = "role"
    return not fence and not region


@dataclass(frozen=True)
class FrameTarget:
    body: str
    mode: EditMode
    needs_wp_block: bool = False
    trailing_newline: bool = False

    def render(self, design: FrameDesign, role: str = "BOX") -> str:
        result = design.markdown(self.body, role) if self.mode == EditMode.MARKDOWN else design.html(self.body)
        if self.needs_wp_block:
            result = wp_html(result)
        return result + ("\n" if self.trailing_newline else "")


def _complete_lines(source: str, start: int, end: int) -> bool:
    return (start == 0 or source[start - 1] == "\n") and (
        start == end or end == len(source) or source[end] == "\n" or source[end - 1] == "\n"
    )


def frame_target(source: str, start: int, end: int, mode: EditMode) -> FrameTarget:
    """Validate document boundaries once for the dialog's source snapshot."""
    body = source[start:end]
    if mode == EditMode.MARKDOWN:
        if not body.strip():
            raise FrameError("select_text")
        if (not _complete_lines(source, start, end) or
                not _markdown_plain(source[:start], allow_regions=True) or
                not _markdown_plain(body, allow_regions=False)):
            raise FrameError("boundary")
        return FrameTarget(body, mode, trailing_newline=body.endswith("\n"))
    parser = _HtmlContext()
    try:
        parser.feed(source[:start])
        if not parser.at_boundary() or parser.blocks not in ([], ["html"]):
            raise FrameError("boundary")
        tags, blocks = list(parser.tags), list(parser.blocks)
        needs_wp_block = mode == EditMode.WORDPRESS and not blocks
        if needs_wp_block and (tags or not _complete_lines(source, start, end)):
            raise FrameError("boundary")
        if re.search(r"<!--\s*/?wp:", body):
            raise FrameError("boundary")
        parser.protected_depth = len(tags)
        parser.feed(body)
        if not parser.at_boundary() or parser.tags != tags or parser.blocks != blocks:
            raise FrameError("boundary")
    except AssertionError as error:
        raise FrameError("boundary") from error
    trailing_newline = body.endswith("\n") or (needs_wp_block and end < len(source) and source[end] != "\n")
    return FrameTarget(body, mode, needs_wp_block=needs_wp_block, trailing_newline=trailing_newline)
