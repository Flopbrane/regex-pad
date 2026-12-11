"""Line-local JSON lexing with cross-line container state, independent of validation."""

from __future__ import annotations

import re

JsonState = tuple[str, ...]
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
LITERAL = re.compile(r"(?:true|false|null)\b")


def json_syntax_spans(text: str, previous: JsonState = ()) -> tuple[list[tuple[int, int, str]], JsonState]:
    """Return Python ranges; quoted braces never change the container stack."""
    stack = list(previous)
    spans: list[tuple[int, int, str]] = []
    position = 0
    while position < len(text):
        start = position
        character = text[position]
        if character.isspace():
            position += 1
            continue
        if character == '"':
            position += 1
            closed = False
            while position < len(text):
                if text[position] == "\\":
                    position += 2
                elif text[position] == '"':
                    position += 1
                    closed = True
                    break
                else:
                    position += 1
            role = "key" if stack and stack[-1] == "o" else "string"
            if role == "key":
                stack[-1] = "O"
            spans.append((start, min(position, len(text)), role if closed else "error"))
        elif character in "{[":
            spans.append((start, start + 1, f"bracket{len(stack) % 6}"))
            # Bound malformed documents as well as valid JSON.
            if len(stack) < 100:
                stack.append("o" if character == "{" else "a")
            position += 1
        elif character in "}]":
            matching = bool(stack) and ((stack[-1] in {"o", "O"}) == (character == "}"))
            if stack:
                stack.pop()
            spans.append((start, start + 1, f"bracket{len(stack) % 6}" if matching else "error"))
            position += 1
        elif character in ":,":
            if character == "," and stack and stack[-1] == "O":
                stack[-1] = "o"
            spans.append((start, start + 1, "punctuation"))
            position += 1
        else:
            match = NUMBER.match(text, position) or LITERAL.match(text, position)
            if match:
                position = match.end()
                spans.append((start, position, "literal" if character in "tfn" else "number"))
            else:
                spans.append((start, start + 1, "error"))
                position += 1
    return spans, tuple(stack)
