"""Linear display-only URL rewriting; leave other CSS declarations intact."""

from __future__ import annotations

import re
from collections.abc import Callable

_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?|(\r\n|[\r\n\f])|(.))", re.DOTALL)


def _unescape(value: str) -> str:
    def decoded(match: re.Match[str]) -> str:
        if match[1]:
            number = int(match[1], 16)
            return chr(number) if 0 < number <= 0x10ffff and not 0xd800 <= number <= 0xdfff else "\ufffd"
        return "" if match[2] else match[3]
    return _ESCAPE.sub(decoded, value)


def _string_end(text: str, start: int, check_cancel: Callable[[], None]) -> int:
    quote = text[start]
    position = start + 1
    while position < len(text):
        if position % 65536 == 0:
            check_cancel()
        if text[position] == "\\":
            position += 2
        elif text[position] == quote:
            return position + 1
        else:
            position += 1
    return len(text)


def rewrite_css_assets(text: str, resolve: Callable[[str], str], check_cancel: Callable[[], None]) -> str:
    """Handle ordinary url() and quoted @import without overlapping regex scans.

    Malformed syntax is retained and remains subject to browser CSP. Comments
    and ordinary strings are never interpreted as resource requests.
    """
    output: list[str] = []
    position = copied = 0
    importing = False
    while position < len(text):
        if position % 65536 == 0:
            check_cancel()
        if text.startswith("/*", position):
            end = text.find("*/", position + 2)
            position = len(text) if end < 0 else end + 2
            continue
        char = text[position]
        if char in "\"'":
            end = _string_end(text, position, check_cancel)
            if importing and end > position + 1 and text[end - 1] == char:
                value = resolve(_unescape(text[position + 1:end - 1]))
                value = value.replace("\\", "\\\\").replace('"', '\\"')
                output.extend((text[copied:position], '"' + value + '"'))
                copied = end
            importing = False
            position = end
            continue
        if text[position:position + 7].lower() == "@import" and (
            position + 7 == len(text) or not (text[position + 7].isalnum() or text[position + 7] in "_-\\")
        ):
            importing = True
            position += 7
            continue
        if text[position:position + 4].lower() == "url(" and (
            position == 0 or not (text[position - 1].isalnum() or text[position - 1] in "_-\\")
        ):
            start = position + 4
            while start < len(text) and text[start].isspace():
                if start % 65536 == 0:
                    check_cancel()
                start += 1
            if start < len(text) and text[start] in "\"'":
                end = _string_end(text, start, check_cancel)
                if end <= start + 1 or text[end - 1] != text[start]:
                    position = end
                    importing = False
                    continue
                value = text[start + 1:end - 1]
                close = end
                while close < len(text) and text[close].isspace():
                    if close % 65536 == 0:
                        check_cancel()
                    close += 1
            else:
                close = start
                while close < len(text) and text[close] != ")":
                    if close % 65536 == 0:
                        check_cancel()
                    close += 2 if text[close] == "\\" else 1
                value = text[start:close].strip()
            if close < len(text) and text[close] == ")":
                resource = resolve(_unescape(value))
                resource = resource.replace("\\", "\\\\").replace('"', '\\"')
                output.extend((text[copied:position], 'url("' + resource + '")'))
                copied = position = close + 1
            else:
                position = max(close, start, position + 4)
            importing = False
            continue
        if not char.isspace():
            importing = False
        position += 1
    output.append(text[copied:])
    check_cancel()
    return "".join(output)
