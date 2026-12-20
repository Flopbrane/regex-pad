"""Locate and recover unclosed HTML attribute quotes without editing the source."""

from __future__ import annotations

import re
from dataclasses import dataclass

_TAG_NAME = r"[A-Za-z][A-Za-z0-9:-]*"
_MARKUP = re.compile(rf"<!--|<!|<\?|</?{_TAG_NAME}(?=[\s/>]|$)")
_NAME = r"[^\s/=>\"'<`]+"
_BARE = r"[^\s>\"'<=`]+"
_ASSIGNMENT = r"\s*=\s*"
_ATTRIBUTE = rf"\s+{_NAME}(?:{_ASSIGNMENT}(?:\"[^\"]*\"|'[^']*'|{_BARE}))?"
_TAG_TAIL = rf"(?:{_ATTRIBUTE})*+\s*/?>"
_ATTRIBUTE_START = re.compile(rf"\s+({_NAME})(?:{_ASSIGNMENT})?")
_BARE_VALUE = re.compile(_BARE)
_LINE_END_DELIMITER = re.compile(r">(?=[ \t\r]*(?:\n|$))")
_QUOTED_BODY_TEXT = {
    quote: re.compile(rf"{quote}(?![\s/>]|{_NAME}{_ASSIGNMENT})[^{quote}<>\r\n]+{quote}(?=[\s<]|$)")
    for quote in ('"', "'")
}
_RAW_END = {
    name: re.compile(rf"</{name}\s*>", re.IGNORECASE)
    for name in ("script", "style", "textarea", "title", "xmp", "iframe", "noembed", "noframes")
}
# Consume runs of ordinary HTML in the regex engine. Only raw-text elements
# and tags requiring recovery need to be examined individually in Python.
_RAW_NAME = rf"(?i:{'|'.join(_RAW_END)})(?=[\s/>]|$)"
_ORDINARY_HTML = re.compile(
    rf"(?:[^<]++|<!--.*?(?:-->|\Z)|<!(?!--)[^>]*>|<\?[^>]*>|"
    rf"</{_TAG_NAME}(?=[\s/>])[^>]*>|<(?!{_RAW_NAME}){_TAG_NAME}(?=[\s/>]){_TAG_TAIL})*+",
    re.DOTALL,
)
_RAW_TAG_TAIL = re.compile(_TAG_TAIL)


@dataclass(frozen=True)
class UnclosedAttributeQuote:
    """Offsets into the original Python string, before any virtual insertions."""

    tag: str
    attribute: str
    quote: str
    opening: int
    insertion: int
    has_tag_end: bool

    @property
    def missing_text(self) -> str:
        return self.quote if self.has_tag_end else self.quote + ">"


def _recover_tag(source: str, tag: str, position: int) -> UnclosedAttributeQuote | None:
    while attribute := _ATTRIBUTE_START.match(source, position):
        position = attribute.end()
        if "=" not in attribute[0] or position == len(source):
            continue
        quote = source[position]
        if quote not in "\"'":
            bare = _BARE_VALUE.match(source, position)
            if bare is None:
                return None
            position = bare.end()
            continue
        closing = source.find(quote, position + 1)
        next_markup = _MARKUP.search(source, position + 1, closing if closing >= 0 else len(source))
        if next_markup is not None:
            boundary = next_markup.start()
        elif closing < 0:
            boundary = len(source)
        elif (source.find(">", position + 1, closing) >= 0
              and _QUOTED_BODY_TEXT[quote].match(source, closing)):
            # The complete start tag failed to parse. A quoted body argument
            # after a possible tag delimiter can supply a misleading quote.
            boundary = closing
        else:
            position = closing + 1
            continue
        # Prefer a trailing '>' over comparison operators earlier in a multiline value.
        value = source[position + 1:boundary].rstrip()
        tag_end = value.find(">")
        for delimiter in _LINE_END_DELIMITER.finditer(value):
            tag_end = delimiter.start()
        insertion = position + 1 + (tag_end if tag_end >= 0 else len(value))
        return UnclosedAttributeQuote(tag, attribute[1].lower(), quote, position, insertion, tag_end >= 0)
    return None


def find_unclosed_attribute_quotes(source: str) -> list[UnclosedAttributeQuote]:
    """Prefer a complete valid start tag, even when its values contain markup."""
    issues: list[UnclosedAttributeQuote] = []
    position = 0
    while position < len(source):
        ordinary = _ORDINARY_HTML.match(source, position)
        if ordinary is not None:
            position = ordinary.end()
        markup = _MARKUP.search(source, position)
        if markup is None:
            break
        position = markup.end()
        if markup[0] == "<!--":
            end = source.find("-->", position)
            position = end + 3 if end >= 0 else len(source)
        elif markup[0][1] in "!?/":
            end = source.find(">", position)
            if end >= 0:
                position = end + 1
        else:
            tag = markup[0][1:].lower()
            tail = _RAW_TAG_TAIL.match(source, position)
            if tail is not None:
                position = tail.end()
            else:
                issue = _recover_tag(source, tag, position)
                if issue is None:
                    continue
                issues.append(issue)
                position = issue.insertion + int(issue.has_tag_end)
            if tag in _RAW_END and not source.endswith("/>", 0, position):
                raw_end = _RAW_END[tag].search(source, position)
                position = raw_end.end() if raw_end is not None else len(source)
    return issues


def with_closed_attribute_quotes(source: str, issues: list[UnclosedAttributeQuote]) -> str:
    """Insert virtual delimiters for downstream lint passes, preserving line numbers."""
    if not issues:
        return source
    parts: list[str] = []
    start = 0
    for issue in issues:
        parts.extend((source[start:issue.insertion], issue.missing_text))
        start = issue.insertion
    parts.append(source[start:])
    return "".join(parts)
