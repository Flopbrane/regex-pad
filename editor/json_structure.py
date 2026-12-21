"""Strict JSON structure with original character ranges; never rewrite on inspection."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field


@dataclass
class JsonNode:
    """One occurrence, including duplicate keys, in the source document."""

    label: str
    path: str
    start: int
    end: int
    kind: str
    children: list[JsonNode] = field(default_factory=list)
    key_start: int | None = None


@dataclass
class JsonStructure:
    root: JsonNode
    duplicates: bool


def parse_json_structure(source: str) -> JsonStructure:
    """Validate strict syntax and retain spans without losing number spelling."""
    if len(source) > 1_000_000:
        raise ValueError("JSON limit: 1,000,000 characters")
    # Bound nesting before the standard decoder allocates a deep structure.
    depth = 0
    for token in re.finditer(r'"(?:[^"\\]|\\.)*"|[\[\]{}]', source):
        if token[0] in ("[", "{"):
            depth += 1
            if depth > 100:
                raise ValueError("JSON limit: 100 nesting levels")
        elif token[0] in ("]", "}"):
            depth -= 1
    for token in re.finditer(r'"(?:[^"\\]|\\.)*"|(?<!\w)(?:-?Infinity|NaN)(?!\w)', source):
        if not token[0].startswith('"'):
            raise json.JSONDecodeError("Invalid JSON constant", source, token.start())
    decoder = json.JSONDecoder(parse_int=str, parse_float=str)
    decoder.decode(source)
    position = 0
    count = 0
    duplicates = False

    def whitespace() -> None:
        nonlocal position
        while position < len(source) and source[position] in " \r\n\t":
            position += 1

    def node(label: str, path: str, key_start: int | None = None) -> JsonNode:
        nonlocal position, count, duplicates
        count += 1
        if count > 20_000:
            raise ValueError("JSON limit: 20,000 items")
        whitespace()
        start = position
        token = source[position]
        children: list[JsonNode] = []
        if token in "{[":
            object_node = token == "{"
            close = "}" if object_node else "]"
            position += 1
            whitespace()
            keys: set[str] = set()
            while source[position] != close:
                child_key_start = position if object_node else None
                if object_node:
                    key, position = decoder.raw_decode(source, position)
                    assert isinstance(key, str)
                    duplicates = duplicates or key in keys
                    keys.add(key)
                    whitespace()
                    position += 1  # validated colon
                    child_label = key
                    child_path = path + "[" + json.dumps(key, ensure_ascii=False) + "]"
                else:
                    child_label = f"[{len(children)}]"
                    child_path = path + child_label
                children.append(node(child_label, child_path, child_key_start))
                whitespace()
                if source[position] == ",":
                    position += 1
                    whitespace()
                else:
                    break
            position += 1
            kind = "object" if object_node else "array"
        else:
            _, position = decoder.raw_decode(source, position)
            kind = ("string" if token == '"' else "boolean" if token in "tf"
                    else "null" if token == "n" else "number")
        return JsonNode(label, path, start, position, kind, children, key_start)

    return JsonStructure(node("$", "$"), duplicates)


def format_json(source: str, node: JsonNode, depth: int = 0, width: int = 2) -> str:
    """Indent containers while preserving every primitive token verbatim."""
    if node.kind not in {"object", "array"}:
        return source[node.start:node.end]
    opening, closing = ("{", "}") if node.kind == "object" else ("[", "]")
    if not node.children:
        return opening + closing
    rows: list[str] = []
    for child in node.children:
        prefix = json.dumps(child.label, ensure_ascii=False) + ": " if node.kind == "object" else ""
        rows.append(" " * width * (depth + 1) + prefix + format_json(source, child, depth + 1, width))
    return opening + "\n" + ",\n".join(rows) + "\n" + " " * width * depth + closing


def format_json_inline(source: str) -> str:
    """Space a validated JSON value on one line without changing its tokens."""
    tokens = re.finditer(r'"(?:[^"\\]|\\.)*"|[^\s"{},:\[\]]+|[{},:\[\]]', source)
    parts: list[str] = []
    previous = ''
    for match in tokens:
        token = match[0]
        if ((token in {'}', ']'} and previous not in {'{', '['})
                or (token not in {':', ',', '}', ']'} and previous in {'{', '[', ':', ','})):
            parts.append(' ')
        parts.append(token)
        previous = token
    return ''.join(parts)
