"""Read-only JSON diagnostics and checks for wp-conv editing dictionaries."""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from string import Formatter
from typing import Any

from editor.json_structure import JsonNode, parse_json_structure
from portable_runtime import bundled_base_dir
from search.css_lint import parse_inline_style_values
from search.html_typo_lint import HtmlTypoLintMessage

_LEGACY = {
    "conversion_rules.json": "standard_rules.json",
    "block_templates.json": "replace_blocks.json",
    "table_block_templates.json": "replace_tables.json",
    "marker_style_schema.json": "standard_markers.json",
}
_REGEX_FLAGS = {"IGNORECASE", "MULTILINE", "DOTALL", "ASCII", "VERBOSE"}
_ITEM_TYPES = {"set", "tuple", "mapping", "union", "join"}
_CONVERTER = re.compile(r"blocks\.[a-z_]+:create_[a-z_]+\Z")
_TABLE_FIELDS = {
    "row": {"cells"}, "cell": {"tag", "attributes", "style", "content"},
    "caption": {"content"},
}
_CONTRACT_FILES = {"standard_rules.json", "replace_blocks.json", "replace_tables.json"}
_OPTIONAL_SECTIONS = {"blocks.table", "dictionaries.text_dict"}
_OPTIONAL_RULES = {"TABLE_BOUNDARY_ROW", "TABLE_BOUNDARY_DIVIDER"}


@lru_cache(maxsize=1)
def _contracts() -> dict[str, Any]:
    path = bundled_base_dir() / "resources" / "wp_conv_dictionary_schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def lint_json_document(
    source: str, load_file_path: Path | None = None,
) -> list[HtmlTypoLintMessage]:
    """Lint the editor buffer, including unsaved changes."""
    source = source.removeprefix("\ufeff")
    try:
        root = parse_json_structure(source).root
    except json.JSONDecodeError as error:
        return [HtmlTypoLintMessage(
            "error", "json_linter.syntax", error.lineno,
            {"column": str(error.colno), "detail": error.msg}, "json_syntax",
        )]
    except (ValueError, RecursionError) as error:
        return [HtmlTypoLintMessage(
            "error", "json_linter.limit", 1, {"detail": str(error)}, "json_syntax",
        )]

    checks = _Checks(source)
    checks.duplicates(root)
    if checks.issues or load_file_path is None:
        return checks.issues
    filename = load_file_path.name.lower()
    filename = _LEGACY.get(filename, filename)
    if filename == "standard_markers.json":
        checks.markers(root)
    elif filename in _CONTRACT_FILES:
        if filename == "standard_rules.json":
            checks.companion_templates(root, load_file_path)
        checks.dictionary(root, filename, _contracts()[filename])
    return checks.issues


class _Checks:
    def __init__(self, source: str) -> None:
        self.source = source
        self.lines = [0, *(match.end() for match in re.finditer("\n", source))]
        self.issues: list[HtmlTypoLintMessage] = []
        self.available_templates: set[str] | None = None

    def add(self, node: JsonNode, key: str, *, severity: str = "error", **values: str) -> None:
        position = node.key_start if node.key_start is not None else node.start
        self.issues.append(HtmlTypoLintMessage(
            severity, "json_linter." + key, bisect_right(self.lines, position),
            {"path": node.path, **values}, "json_syntax" if key == "duplicate" else "wp_conv_dictionary",
        ))

    def string(self, node: JsonNode | None) -> str | None:
        return json.loads(self.source[node.start:node.end]) if node is not None and node.kind == "string" else None

    def duplicates(self, node: JsonNode) -> None:
        names: set[str] = set()
        for child in node.children:
            if node.kind == "object" and child.label in names:
                self.add(child, "duplicate", key_name=child.label)
            names.add(child.label)
            self.duplicates(child)

    def members(self, node: JsonNode, required: tuple[str, ...] | list[str] | set[str]) -> dict[str, JsonNode]:
        if node.kind != "object":
            self.add(node, "type", expected="object")
            return {}
        children = {child.label: child for child in node.children}
        for key in sorted(required):
            if key not in children:
                self.add(node, "missing", key_name=key)
        return children

    def markers(self, root: JsonNode) -> None:
        fields = self.members(root, ("version", "roles", "role_properties", "table_properties"))
        for key, node in fields.items():
            if key == "version":
                if self.source[node.start:node.end] != "1":
                    self.add(node, "version")
            elif key in {"roles", "role_properties", "table_properties"} and (
                node.kind != "array" or not all(self.string(item) for item in node.children)
            ):
                self.add(node, "type", expected="array of strings")

    def dictionary(self, root: JsonNode, filename: str, contract: dict[str, Any]) -> None:
        required = set(contract)
        if filename == "replace_blocks.json":
            required -= _OPTIONAL_SECTIONS
        if filename == "replace_tables.json":
            required.add("schema_version")
        sections = self.members(root, required)
        if (filename == "replace_tables.json" and (version := sections.get("schema_version")) is not None
                and self.source[version.start:version.end] != "1"):
            self.add(version, "version")
        rules: dict[str, JsonNode] = {}
        for section, expected in contract.items():
            if section not in sections:
                continue
            keys = set(expected)
            if filename == "standard_rules.json" and section == "converters.markdown_it_converter":
                keys -= _OPTIONAL_RULES
            entries = self.members(sections[section], keys)
            if filename == "standard_rules.json":
                rules.update((f"{section}.{name}", node) for name, node in entries.items())
            elif filename == "replace_blocks.json":
                for name, node in entries.items():
                    self.template(node, expected.get(name))
            else:
                self.table_entries(entries, expected)
        if filename == "standard_rules.json":
            for section, node in sections.items():
                if section not in contract:
                    rules.update((f"{section}.{child.label}", child) for child in self.members(node, ()).values())
            self.rules(rules)

    def companion_templates(self, root: JsonNode, load_file_path: Path) -> None:
        folder = load_file_path.parent
        if folder.name.lower() == "standard_dict":
            folder = folder.parent
        for name in ("replace_dict/replace_blocks.json", "block_templates.json"):
            path = folder / name
            try:
                with path.open(encoding="utf-8-sig") as stream:
                    source = stream.read(1_000_001)
            except FileNotFoundError:
                continue
            except (OSError, UnicodeError):
                self.add(root, "companion", file=name)
                return
            try:
                structure = parse_json_structure(source)
                if structure.duplicates or structure.root.kind != "object":
                    raise ValueError
            except (ValueError, RecursionError):
                self.add(root, "companion", file=name)
                return
            self.available_templates = {
                f"{section.label}.{child.label}"
                for section in structure.root.children if section.kind == "object"
                for child in section.children if child.kind == "string"
            }
            # wp-conv supplies the new shared line break when using a legacy template file.
            self.available_templates.add("dictionaries.text_dict.TEXT_LINE_BREAK_HTML")
            return

    def template(self, node: JsonNode, allowed: list[str] | None, required: set[str] | None = None) -> None:
        value = self.string(node)
        if value is None:
            self.add(node, "type", expected="string")
            return
        try:
            fields = set()
            for _, field, spec, conversion in Formatter().parse(value):
                if field is not None:
                    if not field.isidentifier() or spec or conversion:
                        raise ValueError(field)
                    fields.add(field)
        except ValueError:
            self.add(node, "template")
            return
        if allowed is not None:
            for field in sorted(fields.difference(allowed)):
                self.add(node, "template_field", severity="warning", field=field)
        for field in sorted((required or set()).difference(fields)):
            self.add(node, "template_required", field=field)

    def table_entries(self, entries: dict[str, JsonNode], expected: dict[str, list[str]]) -> None:
        for name, node in entries.items():
            if name in {"cell_style", "section_open", "section_close"}:
                values = self.members(node, expected.get(name, []))
                for css in values.values():
                    self.template(css, [])
                    if name == "cell_style" and (value := self.string(css)) is not None:
                        if parse_inline_style_values(value) is None:
                            self.add(css, "cell_style")
                        elif parse_inline_style_values(value, reject_duplicates=True) is None:
                            self.add(css, "cell_duplicate")
            else:
                fields = expected.get(name, [] if name == "table_open_auto_layout" else None)
                self.template(node, fields, _TABLE_FIELDS.get(name))

    def rules(self, rules: dict[str, JsonNode]) -> None:
        graph: dict[str, set[str]] = {name: set() for name in rules}

        def visit(node: JsonNode, name: str) -> None:
            if node.kind == "object":
                members = {child.label: child for child in node.children}
                if "$ref" in members:
                    target = self.string(members["$ref"])
                    if target not in rules:
                        self.add(members["$ref"], "reference", target=target or "")
                    elif target is not None:
                        graph[name].add(target)
                elif "$type" in members:
                    self.rule_type(node, members)
            for child in node.children:
                visit(child, name)

        for name, node in rules.items():
            visit(node, name)
        try:
            TopologicalSorter(graph).prepare()
        except CycleError as error:
            cycle = error.args[1]
            self.add(rules[cycle[0]], "cycle", target=" → ".join(cycle))

    def rule_type(self, node: JsonNode, members: dict[str, JsonNode]) -> None:
        kind = self.string(members["$type"])
        if kind == "regex":
            pattern = members.get("pattern")
            flags = members.get("flags")
            flag_names = [self.string(flag) for flag in flags.children] if flags is not None else []
            if flags is not None and (flags.kind != "array" or any(flag not in _REGEX_FLAGS for flag in flag_names)):
                self.add(flags, "regexp", detail="flags")
            if pattern is None or pattern.kind not in {"string", "object"}:
                self.add(node, "regexp", detail="pattern")
            elif (value := self.string(pattern)) is not None:
                try:
                    re.compile(value, sum({getattr(re, flag) for flag in flag_names
                                          if flag is not None and flag in _REGEX_FLAGS}))
                except re.error as error:
                    self.add(pattern, "regexp", detail=str(error))
        elif kind == "converter":
            if not _CONVERTER.fullmatch(self.string(members.get("name")) or ""):
                self.add(node, "rule_type", kind=kind)
        elif kind == "template":
            target = self.string(members.get("name")) or ""
            section, _, name = target.rpartition(".")
            if not section or not name:
                self.add(node, "rule_type", kind=kind)
            elif self.available_templates is not None and target not in self.available_templates:
                self.add(node, "template_reference", target=target)
        elif kind in _ITEM_TYPES:
            if "items" not in members or members["items"].kind != "array":
                self.add(node, "rule_type", kind=kind)
        else:
            self.add(node, "rule_type", kind=kind or "")
