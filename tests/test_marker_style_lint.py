"""@@@style の共通辞書によるMarkdown診断を確認します。"""

import json
from pathlib import Path

from marker_style_spec import parse_marker
from search.marker_style_lint import lint_marker_styles


def test_style_marker_uses_defaults_for_missing_fields() -> None:
    assert parse_marker('@@@INFO(style="padding:18px")') == (
        "INFO",
        {"padding": "18px"},
    )
    assert parse_marker("@@@INFO") == ("INFO", {})


def test_invalid_style_reports_line_and_ignores_code() -> None:
    document = (
        '```markdown\n@@@INFO(style="padding:bad")\n```\n'
        '@@@INFO(style="padding:18px")\n'
        '@@@TABLE(style="tbody-stripe:bad")'
    )
    issues = lint_marker_styles(document)
    assert len(issues) == 1
    assert issues[0].line_number == 5
    assert issues[0].severity == "error"


def test_inserted_role_templates_offer_every_property_and_remain_valid() -> None:
    snippets = json.loads(
        (Path(__file__).parents[1] / "dictionaries" / "markdown_dict.json").read_text(
            encoding="utf-8"
        )
    )
    from marker_style_spec import schema

    for role in schema()["roles"]:
        key = f"tag.markdown.policy.marker_{role.lower()}"
        snippet = next(item["template"] for item in snippets if item["label_key"] == key)
        marker_line = snippet.splitlines()[1]
        parsed = parse_marker(marker_line)
        assert parsed is not None and parsed[0] == role
        assert set(parsed[1]) == set(schema()["role_properties"])
        assert not lint_marker_styles(snippet)


def test_border_style_samples_and_removed_attributes() -> None:
    for line_style in ("solid", "dashed", "dotted", "double"):
        assert parse_marker(f'@@@INFO(style="border-style:{line_style}")') == (
            "INFO", {"border-style": line_style}
        )
    assert parse_marker('@@@INFO(style="padding:18px")') == (
        "INFO", {"padding": "18px"}
    )
