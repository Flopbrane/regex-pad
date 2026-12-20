"""Read an inline declaration list and patch only explicitly changed values."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import escape, unescape

from editor.frame_designer import BORDER_STYLES, SIDES, FrameBorder, FrameError

_TOKEN = re.compile(
    r'''/\*.*?\*/|/\*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\\.|[;()[\]{}"']''', re.DOTALL,
)
_ENTITY = re.compile(r"&(?:\#[0-9]+;?|\#[xX][0-9a-fA-F]+;?|[A-Za-z][A-Za-z0-9]*;)")
_PROPERTY = re.compile(r"(?:--[\w-]+|-?[A-Za-z][\w-]*)\s*:")
_IMPORTANT = re.compile(r"!\s*important\s*$", re.IGNORECASE)
_BORDER = re.compile(r"border-(top|right|bottom|left)-(color|style|width)\Z")
_PIXELS = re.compile(r"(?:0|([0-9]*\.?[0-9]+)px)\Z", re.IGNORECASE)
_SIDED = {"margin", "padding", "border-radius"}
_SHORTHANDS = {"background-color": {"background"}, "font-size": {"font"}, "font-family": {"font"},
               "line-height": {"font"}, "font-weight": {"font"}, "font-style": {"font"},
               "text-decoration-line": {"text-decoration"}, "overflow": {"overflow-x", "overflow-y"},
               "overflow-x": {"overflow"}, "overflow-y": {"overflow"}, "gap": {"row-gap", "column-gap"},
               "flex-wrap": {"flex-flow"}, "align-items": {"place-items"}, "justify-content": {"place-content"}}


@dataclass(frozen=True)
class Declaration:
    name: str
    value: str
    important: bool
    start: int
    value_start: int
    value_end: int
    end: int


@dataclass(frozen=True)
class FrameStyle:
    raw: str
    quote: str = ""

    def __post_init__(self) -> None:
        decoded: list[str] = []
        offsets = [0]
        position = 0
        if self.quote:
            for match in _ENTITY.finditer(self.raw):
                decoded.append(self.raw[position:match.start()])
                offsets.extend(range(position + 1, match.start() + 1))
                value = unescape(match[0])
                if not value:
                    raise FrameError("existing_style")
                decoded.append(value)
                offsets.extend([match.start()] * (len(value) - 1) + [match.end()])
                position = match.end()
        decoded.append(self.raw[position:])
        offsets.extend(range(position + 1, len(self.raw) + 1))
        object.__setattr__(self, "_source", "".join(decoded))
        object.__setattr__(self, "_offsets", tuple(offsets))
        object.__setattr__(self, "declarations", _declarations(self._source))

    _source: str = field(init=False, repr=False)
    _offsets: tuple[int, ...] = field(init=False, repr=False)
    declarations: tuple[Declaration, ...] = field(init=False)

    def winner(self, name: str) -> Declaration | None:
        return max(
            (item for item in self.declarations if _affects(item.name, name)),
            key=lambda item: (item.important, item.start), default=None,
        )

    def properties(self) -> dict[str, str]:
        values: dict[str, str] = {}
        for item in sorted(self.declarations, key=lambda declaration: declaration.important):
            values[item.name] = item.value
        return values

    def render(self, changes: dict[str, str]) -> str:
        replacements: list[tuple[int, int, str]] = []
        additions: list[str] = []
        ordered = sorted(changes.items(), key=lambda item: item[0] in {"overflow-x", "overflow-y"})
        for name, value in ordered:
            winner = self.winner(name)
            changed_overflow = name in {"overflow-x", "overflow-y"} and bool(changes.get("overflow"))
            if not value:
                # A shorthand cannot be cleared without changing related CSS.
                if any((item.name != name and _affects(item.name, name))
                       or (item.name == name and "/*" in self._source[item.start:item.end])
                       for item in self.declarations):
                    raise FrameError("existing_clear")
                replacements.extend(
                    (item.start, item.end, "") for item in self.declarations if item.name == name
                )
            elif (not changed_overflow and winner is not None and winner.name == name
                  and "/*" not in self._source[winner.value_start:winner.value_end]):
                replacements.append((winner.value_start, winner.value_end, value))
            else:
                shorthand = self.winner("overflow") if changed_overflow else None
                important = " !important" if (
                    (winner is not None and winner.important) or (shorthand is not None and shorthand.important)
                ) else ""
                additions.append(f"{name}: {value}{important};")
        result = self.raw
        if additions:
            needs_semicolon = self.declarations and self._source[self.declarations[-1].end - 1] != ";"
            prefix = ";" if needs_semicolon else ""
            result += prefix + (" " if result and not result[-1].isspace() else "") + self._encode(" ".join(additions))
        for start, end, value in sorted(replacements, reverse=True):
            result = result[:self._offsets[start]] + self._encode(value) + result[self._offsets[end]:]
        return result

    def _encode(self, value: str) -> str:
        return escape(value, quote=True) if self.quote else value

    def border(self, side: str) -> FrameBorder:
        values = {"width": "medium", "style": "none", "color": "#999999"}
        for part in values:
            item = self.winner(f"border-{side}-{part}")
            if item is not None and (value := _border_part(item, side, part)) is not None:
                values[part] = value
        width = _PIXELS.fullmatch(values["width"])
        pixels = float(width[1] or 0) if width is not None else {"thin": 1, "medium": 3, "thick": 5}.get(values["width"], 0)
        color = values["color"]
        if re.fullmatch(r"#[0-9a-f]{3}", color, re.IGNORECASE):
            color = "#" + "".join(character * 2 for character in color[1:])
        if not re.fullmatch(r"#[0-9a-f]{6}|transparent", color, re.IGNORECASE):
            color = "#999999"
        return FrameBorder(min(pixels, 9999), values["style"] if values["style"] in BORDER_STYLES else "none", color)


def _declarations(source: str) -> tuple[Declaration, ...]:
    parts: list[tuple[int, int, int]] = []
    mask = list(source)
    stack: list[str] = []
    start = 0
    for match in _TOKEN.finditer(source):
        token = match[0]
        if token in {"/*", '"', "'"}:
            raise FrameError("existing_style")
        if token.startswith("/*"):
            mask[match.start():match.end()] = " " * len(token)
        elif token in {"(", "[", "{"}:
            stack.append({"(": ")", "[": "]", "{": "}"}[token])
        elif token in {")", "]", "}"}:
            if not stack or stack.pop() != token:
                raise FrameError("existing_style")
        elif token == ";" and not stack:
            parts.append((start, match.start(), match.end()))
            start = match.end()
    if stack:
        raise FrameError("existing_style")
    parts.append((start, len(source), len(source)))
    masked = "".join(mask)
    declarations: list[Declaration] = []
    for start, stop, end in parts:
        start += len(masked[start:stop]) - len(masked[start:stop].lstrip())
        if start >= stop:
            continue
        match = _PROPERTY.match(masked, start, stop)
        if match is None:
            raise FrameError("existing_style")
        name = match[0][:-1].strip().lower()
        priority = _IMPORTANT.search(masked, match.end(), stop)
        value_start = match.end()
        value_end = priority.start() if priority is not None else stop
        value_start += len(masked[value_start:value_end]) - len(masked[value_start:value_end].lstrip())
        value_end = value_start + len(masked[value_start:value_end].rstrip())
        declarations.append(Declaration(
            name, masked[value_start:value_end], priority is not None, start, value_start, value_end, end,
        ))
    return tuple(declarations)


def _affects(other: str, name: str) -> bool:
    if other in {name, "all"} or other in _SHORTHANDS.get(name, ()):
        return True
    if name in _SIDED and other.startswith(name + "-"):
        return True
    if match := _BORDER.fullmatch(name):
        side, part = match.groups()
        return (other in {"border", f"border-{side}", f"border-{part}"}
                or other.startswith(("border-inline", "border-block")))
    return False


def _border_part(item: Declaration, side: str, part: str) -> str | None:
    if item.name == f"border-{side}-{part}":
        return item.value.lower()
    tokens = re.findall(r"[^\s(]+\([^)]*\)|\S+", item.value.lower())
    if item.name == f"border-{part}" and 1 <= len(tokens) <= 4:
        index = SIDES.index(side)
        indices = ((0, 0, 0, 0), (0, 1, 0, 1), (0, 1, 2, 1), (0, 1, 2, 3))
        return tokens[indices[len(tokens) - 1][index]]
    if item.name in {"border", f"border-{side}"}:
        for token in tokens:
            width = bool(_PIXELS.fullmatch(token)) or token in {"thin", "medium", "thick"}
            style = token in {*BORDER_STYLES, "hidden", "groove", "ridge", "inset", "outset"}
            if (part == "width" and width) or (part == "style" and style) or (part == "color" and not (width or style)):
                return token
    return None
