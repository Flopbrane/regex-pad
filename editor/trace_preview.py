"""Map source HTML elements to anchors in the trace dialog's Qt preview."""

from __future__ import annotations

from bisect import bisect_right
from html.parser import HTMLParser

_RENDERED_TAGS = frozenset({
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "section", "article",
    "blockquote", "pre", "ul", "ol", "li", "table", "tr", "td", "th",
    "figure", "hr", "img", "br", "span", "strong", "em", "b", "i", "u",
    "a", "code", "small", "sup", "sub", "dl", "dt", "dd", "header",
    "footer", "nav", "main", "aside", "details", "summary",
})


class _AnchorParser(HTMLParser):
    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.line_starts = [0]
        self.line_starts.extend(index + 1 for index, char in enumerate(source) if char == "\n")
        self.positions: list[int] = []
        self.insertions: list[tuple[int, str]] = []
        self.link_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.link_depth:
            self._mark(tag)
        if tag == "a":
            self.link_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.link_depth:
            self._mark(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.link_depth:
            self.link_depth -= 1

    def _mark(self, tag: str) -> None:
        if tag not in _RENDERED_TAGS:
            return
        line, column = self.getpos()
        position = self.line_starts[line - 1] + column
        self.positions.append(position)
        self.insertions.append((position, f'<a name="trace-source-{position}"></a>'))


def marked_html(source: str) -> tuple[str, list[int]]:
    """Return full HTML with invisible navigation anchors and source offsets."""
    parser = _AnchorParser(source)
    parser.feed(source)
    parser.close()
    fragments: list[str] = []
    previous = 0
    for position, marker in parser.insertions:
        fragments.extend((source[previous:position], marker))
        previous = position
    fragments.append(source[previous:])
    return "".join(fragments), parser.positions


def element_at_line(positions: list[int], source_position: int) -> int | None:
    """Find the element owning the first visible source line."""
    index = bisect_right(positions, source_position) - 1
    if index < 0:
        return positions[0] if positions else None
    return positions[index]
