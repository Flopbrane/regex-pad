"""エディターで表示するJavaScriptの基本字句を行単位で識別する。"""

from __future__ import annotations

import re
from enum import IntEnum
from functools import lru_cache

from editor.edit_mode import javascript_reference


class JavaScriptState(IntEnum):
    """次の行に引き継ぐ字句の状態を表す。"""

    NORMAL = 0
    COMMENT = 1
    SINGLE = 2
    DOUBLE = 3
    TEMPLATE = 4


_QUOTES = {"'": JavaScriptState.SINGLE, '"': JavaScriptState.DOUBLE, "\x60": JavaScriptState.TEMPLATE}
_DELIMITERS = {state: delimiter for delimiter, state in _QUOTES.items()}
_DIGITS = r"[0-9](?:_?[0-9])*"
_TOKENS = re.compile(
    r"(?P<comment>//[^\r\n]*|/\*)|(?P<quote>['\"\x60])|"
    rf"(?<![\w$])(?P<number>0[xX][0-9a-fA-F](?:_?[0-9a-fA-F])*n?|0[bB][01](?:_?[01])*n?|"
    rf"0[oO][0-7](?:_?[0-7])*n?|{_DIGITS}n|(?:{_DIGITS}(?:\.(?:{_DIGITS})?)?|\.(?:{_DIGITS}))(?:[eE][+-]?{_DIGITS})?)"
    r"(?![\w$])|(?P<word>#?(?:[^\W\d]|[$])[\w$\u200c\u200d]*)"
)


@lru_cache(maxsize=1)
def _words() -> dict[str, str]:
    """キーワードとリテラルを基準辞書から分類する。"""
    reference = javascript_reference()
    return {
        **dict.fromkeys(reference["keywords"], "keyword"),
        **dict.fromkeys(reference["literals"], "literal"),
    }


def _quoted_end(text: str, start: int, state: JavaScriptState) -> tuple[int, JavaScriptState]:
    """クォートの終端と、次の行へ持ち越す状態を求める。"""
    position = start
    delimiter = _DELIMITERS[state]
    while position < len(text):
        character = text[position]
        if character == delimiter:
            return position + 1, JavaScriptState.NORMAL
        if character == "\\":
            if position + 1 == len(text):
                return len(text), state
            position += 1
        position += 1
    return len(text), state if state is JavaScriptState.TEMPLATE else JavaScriptState.NORMAL


def javascript_spans(
    text: str, state: JavaScriptState = JavaScriptState.NORMAL,
) -> tuple[list[tuple[int, int, str]], JavaScriptState]:
    """行の色付け範囲と次行への状態を返す。"""
    spans: list[tuple[int, int, str]] = []
    position = 0
    if state is JavaScriptState.COMMENT:
        closing = text.find("*/")
        if closing < 0:
            return [(0, len(text), "comment")], state
        position = closing + 2
        spans.append((0, position, "comment"))
    elif state in _DELIMITERS:
        position, state = _quoted_end(text, position, state)
        spans.append((0, position, "string"))
        if state is not JavaScriptState.NORMAL:
            return spans, state
    while token := _TOKENS.search(text, position):
        start, position = token.span()
        if token["comment"]:
            if token["comment"] == "/*":
                closing = text.find("*/", position)
                if closing < 0:
                    spans.append((start, len(text), "comment"))
                    return spans, JavaScriptState.COMMENT
                position = closing + 2
            spans.append((start, position, "comment"))
        elif quote := token["quote"]:
            position, state = _quoted_end(text, position, _QUOTES[quote])
            spans.append((start, position, "string"))
            if state is not JavaScriptState.NORMAL:
                return spans, state
        elif token["number"]:
            spans.append((start, position, "number"))
        elif (category := _words().get(token["word"])) and (start == 0 or text[start - 1] != "."):
            spans.append((start, position, category))
    return spans, JavaScriptState.NORMAL
