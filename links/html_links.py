"""Source-preserving HTML anchor discovery and explicit edit plans.

Offsets are Python string offsets. No serialization of the surrounding HTML is
performed. Ambiguous anchors are listed but excluded from modification.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html import escape, unescape
from html.parser import HTMLParser

from links.classifier import LinkKind, SiteDomainPolicy, classify_link

_ATTRIBUTE = re.compile(
    r'''\s+(?P<name>[^\s/=>"'<`]+)(?:\s*=\s*(?:"(?P<double>[^"]*)"|'(?P<single>[^']*)'|(?P<bare>[^\s>"'<=`]+)))?'''
)
_RAW_ELEMENTS = {"script", "style", "textarea", "title", "xmp", "iframe", "noembed", "noframes",
                 "noscript", "plaintext"}


class LinkEditError(ValueError):
    """A link cannot be edited without making unsafe assumptions."""


@dataclass(frozen=True)
class Attribute:
    name: str
    value: str
    start: int
    end: int


@dataclass(frozen=True)
class HtmlLink:
    start: int
    end: int
    close_end: int
    line: int
    label: str
    attributes: tuple[Attribute, ...]
    editable: bool

    def value(self, name: str) -> str:
        return next((attr.value for attr in self.attributes if attr.name == name), "")


@dataclass(frozen=True)
class LinkEdit:
    start: int
    end: int
    replacement: str


@dataclass(frozen=True)
class LinkPlan:
    source: str
    edits: tuple[LinkEdit, ...]
    changed_links: int = 0
    skipped_links: int = 0

    def preview(self) -> str:
        result = self.source
        for edit in sorted(self.edits, key=lambda item: item.start, reverse=True):
            result = result[:edit.start] + edit.replacement + result[edit.end:]
        return result


def _attributes(tag: str) -> tuple[tuple[Attribute, ...], bool]:
    attributes: list[Attribute] = []
    position = 2  # <a, case insensitive at the parser boundary.
    while match := _ATTRIBUTE.match(tag, position):
        value = next((match.group(key) for key in ("double", "single", "bare")
                      if match.group(key) is not None), "")
        attributes.append(Attribute(match["name"].lower(), unescape(value), match.start(), match.end()))
        position = match.end()
    names = [attr.name for attr in attributes]
    safe = tag[position:].strip() == ">" and len(names) == len(set(names))
    return tuple(attributes), safe


class _AnchorParser(HTMLParser):
    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=True)
        self.source = source
        self.line_offsets = [0]
        self.line_offsets.extend(match.end() for match in re.finditer("\n", source))
        self.links: list[HtmlLink] = []
        self.open_links: list[int] = []
        self.raw_element = ""
        self.anchor_ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.raw_element:
            return
        for name, value in attrs:
            if value and (name == "id" or (tag == "a" and name == "name")):
                self.anchor_ids.add(value)
        if tag in _RAW_ELEMENTS:
            self.raw_element = tag
            return
        if tag != "a":
            return
        line, column = self.getpos()
        start = self.line_offsets[line - 1] + column
        raw = self.get_starttag_text() or ""
        attributes, safe = _attributes(raw)
        if self.open_links:
            safe = False
            for index in self.open_links:
                self.links[index] = replace(self.links[index], editable=False)
        self.open_links.append(len(self.links))
        self.links.append(HtmlLink(start, start + len(raw), -1, line, "", attributes, safe))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Self-closing anchors are not valid HTML link containers.
        self.handle_starttag(tag, attrs)
        if tag == "a" and self.open_links and not self.raw_element:
            index = self.open_links.pop()
            self.links[index] = replace(self.links[index], editable=False)

    def handle_endtag(self, tag: str) -> None:
        if self.raw_element:
            if tag == self.raw_element and tag != "plaintext":
                self.raw_element = ""
            return
        if tag == "a" and self.open_links:
            index = self.open_links.pop()
            line, column = self.getpos()
            close_start = self.line_offsets[line - 1] + column
            close_end = self.source.find(">", close_start) + 1
            self.links[index] = replace(self.links[index], close_end=close_end)

    def handle_data(self, data: str) -> None:
        if not self.raw_element:
            for index in self.open_links:
                link = self.links[index]
                self.links[index] = replace(link, label=link.label + data)


def find_links(source: str) -> tuple[HtmlLink, ...]:
    return inspect_document_links(source)[0]


def inspect_document_links(source: str) -> tuple[tuple[HtmlLink, ...], frozenset[str]]:
    """Collect anchors and live id/name destinations in the same parse."""
    parser = _AnchorParser(source)
    parser.feed(source)
    parser.close()
    return (tuple(replace(link, editable=link.editable and link.close_end >= link.end)
                  for link in parser.links), frozenset(parser.anchor_ids))


def _opening_tag(source: str, link: HtmlLink, changes: dict[str, str]) -> LinkEdit:
    if not link.editable:
        raise LinkEditError("ambiguous_anchor")
    tag = source[link.start:link.end]
    patches: list[LinkEdit] = []
    additions = []
    for name, value in changes.items():
        attribute = next((attr for attr in link.attributes if attr.name == name), None)
        if attribute is not None:
            if value == attribute.value:
                continue
            original = tag[attribute.start:attribute.end]
            spacing = original[:len(original) - len(original.lstrip())]
            patches.append(LinkEdit(attribute.start, attribute.end,
                                    f'{spacing}{name}="{escape(value, quote=True)}"'))
        elif value:
            additions.append(f' {name}="{escape(value, quote=True)}"')
    for patch in sorted(patches, key=lambda item: item.start, reverse=True):
        tag = tag[:patch.start] + patch.replacement + tag[patch.end:]
    if additions:
        tag = tag[:-1] + "".join(additions) + ">"
    return LinkEdit(link.start, link.end, tag)


def update_link_plan(
    source: str, link: HtmlLink, href: str, target: str, rel: str,
) -> LinkPlan:
    if link not in find_links(source):
        raise LinkEditError("stale_target")
    if classify_link(href).kind in {LinkKind.EMPTY, LinkKind.INVALID, LinkKind.SPECIAL}:
        raise LinkEditError("unsupported_href")
    if (any(ord(char) < 32 for char in target)
            or any(ord(char) < 32 and char not in "\t\n\r\f" for char in rel)):
        raise LinkEditError("invalid_attribute")
    edit = _opening_tag(source, link, {"href": href, "target": target, "rel": rel})
    edits = () if edit.replacement == source[edit.start:edit.end] else (edit,)
    return LinkPlan(source, edits, len(edits))


def external_attributes_plan(source: str, policy: SiteDomainPolicy) -> LinkPlan:
    if not policy.domains:
        raise LinkEditError("configure_domains_first")
    edits: list[LinkEdit] = []
    skipped = 0
    for link in find_links(source):
        if not link.editable:
            skipped += 1
            continue
        if classify_link(link.value("href"), policy).kind != LinkKind.EXTERNAL:
            continue
        changes: dict[str, str] = {}
        if not any(attr.name == "target" for attr in link.attributes):
            changes["target"] = "_blank"
        rel = link.value("rel")
        existing = {token.lower() for token in rel.split()}
        missing = [token for token in ("noopener", "noreferrer") if token not in existing]
        if missing:
            changes["rel"] = rel + (" " if rel and not rel[-1].isspace() else "") + " ".join(missing)
        edit = _opening_tag(source, link, changes)
        if edit.replacement != source[edit.start:edit.end]:
            edits.append(edit)
    return LinkPlan(source, tuple(edits), len(edits), skipped)


def create_link_plan(
    source: str, start: int, end: int, href: str, label: str,
    policy: SiteDomainPolicy,
) -> LinkPlan:
    if not 0 <= start <= end <= len(source):
        raise LinkEditError("invalid_range")
    kind = classify_link(href, policy).kind
    if kind in {LinkKind.EMPTY, LinkKind.INVALID, LinkKind.SPECIAL}:
        raise LinkEditError("unsupported_href")
    # Selected source is plain text only. Do not wrap tags or cross WP blocks.
    selected = source[start:end]
    if any(char in selected for char in "<>\n\r") or "\n" in label or not label:
        raise LinkEditError("select_plain_text")
    if any(match.start() < boundary < match.end()
           for match in re.finditer(r"&(?:#[xX][0-9a-fA-F]+|#[0-9]+|[a-zA-Z][a-zA-Z0-9]+);", source)
           for boundary in (start, end)):
        raise LinkEditError("partial_entity")
    # Validate the insertion context by parsing an inert marker anchor. This
    # excludes comments, raw-text elements, attribute strings and existing links.
    marker = '<a href="#regexpad-new-link"></a>'
    probe = source[:start] + marker + source[end:]
    matches = [link for link in find_links(probe) if link.start == start]
    if len(matches) != 1 or not matches[0].editable or matches[0].end != start + len(marker) - 4:
        raise LinkEditError("invalid_insertion_context")
    attributes = ' target="_blank" rel="noopener noreferrer"' if kind == LinkKind.EXTERNAL else ""
    replacement = f'<a href="{escape(href, quote=True)}"{attributes}>{escape(label)}</a>'
    return LinkPlan(source, (LinkEdit(start, end, replacement),), 1)
