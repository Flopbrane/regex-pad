"""@@@style の共通辞書によるMarkdown診断を確認します。"""

import json
from pathlib import Path

import pytest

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


def test_indented_markers_are_literal_code_examples() -> None:
    source = (
        '    @@@INFO(style="color:wrong")\n'
        '\t@@@TABLE(style="tbody-stripe:wrong")\n'
        '  \t@@@WARNING(style="padding:wrong")\n'
        '   @@@INFO(style="color:#112233")\n本文\n@@@END\n'
        '@@@INFO(style="color:wrong")\n本文\n@@@END'
    )
    issues = lint_marker_styles(source)
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (7, "marker_style_lint.invalid_style"),
    ]


def test_html_code_examples_do_not_trigger_marker_errors() -> None:
    source = (
        '<pre>\n@@@INFO(style="color:wrong")\n'
        '<code>\n@@@TABLE(style="tbody-stripe:wrong")\n</code>\n'
        '@@@WARNING(style="padding:wrong")\n</pre>\n'
        '<code>\n@@@BOX(style="color:wrong")\n</code>\n'
        '<!--\n@@@CAUTION(style="color:wrong")\n-->\n'
        '@@@INFO(style="color:wrong")\n本文\n@@@END'
    )
    issues = lint_marker_styles(source)
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (14, "marker_style_lint.invalid_style"),
    ]


def test_indented_layout_example_does_not_hide_later_errors() -> None:
    source = '    ::: example\n\n@@@INFO(style="color:wrong")\n本文\n@@@END'
    issues = lint_marker_styles(source)
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (3, "marker_style_lint.invalid_style"),
    ]


@pytest.mark.parametrize("opening", ["<pre>", "<code>", "<!--"])
def test_indented_html_openers_do_not_hide_later_errors(opening: str) -> None:
    source = f'    {opening}\n\n@@@INFO(style="color:wrong")\n本文\n@@@END'
    issues = lint_marker_styles(source)
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (3, "marker_style_lint.invalid_style"),
    ]


@pytest.mark.parametrize("wrapper", ["<pre>\nliteral\n    </pre>", "<!--\nliteral\n    -->"])
def test_indented_html_closers_restore_marker_validation(wrapper: str) -> None:
    source = f'{wrapper}\n\n@@@INFO(style="color:wrong")\n本文\n@@@END'
    issues = lint_marker_styles(source)
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (5, "marker_style_lint.invalid_style"),
    ]


def test_literal_fences_inside_html_examples_do_not_mask_later_markers() -> None:
    source = (
        '<pre>\n```\n@@@BOX(style="color:wrong")\n</pre>\n\n'
        '@@@INFO(style="color:wrong")\n本文\n@@@END'
    )
    issues = lint_marker_styles(source)
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (6, "marker_style_lint.invalid_style"),
    ]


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


@pytest.mark.parametrize("role", ["IMPORTANT", "INFO", "ADVICE", "CAUTION", "WARNING", "BOX"])
def test_empty_and_valid_style_on_callout_are_not_errors(role: str) -> None:
    for style in ('', 'color:#112233;border-style:dashed'):
        source = f'@@@{role}(style="{style}")\n本文\n@@@END'
        assert not lint_marker_styles(source)


def test_empty_style_on_end_is_valid_but_toc_is_disabled() -> None:
    assert parse_marker('@@@END(style="")') == ("END", {})
    assert not lint_marker_styles('@@@INFO(style="")\n本文\n@@@END(style="")')
    assert [issue.line_number for issue in lint_marker_styles('@@@TOC\n@@@TOC(style="")')] == [1, 2]


def test_only_invalid_style_values_are_style_errors() -> None:
    source = (
        '@@@INFO(style="")\n本文\n@@@END\n'
        '@@@TABLE(style="header-background-color:#123456")\n| 項目 |\n| --- |\n| 値 |\n'
        '@@@WARNING(style="unknown:1px")\n本文\n@@@END\n'
        '@@@BOX(style="color:wrong")\n本文\n@@@END'
    )
    issues = lint_marker_styles(source)
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (8, "marker_style_lint.invalid_style"),
        (11, "marker_style_lint.invalid_style"),
    ]


def test_table_structure_has_its_own_diagnostic() -> None:
    issues = lint_marker_styles('@@@TABLE(style="")\n本文')
    assert [(issue.line_number, issue.message_key) for issue in issues] == [
        (1, "marker_style_lint.invalid_table_structure"),
    ]


def test_table_column_placeholder_requires_a_number() -> None:
    source = (
        '@@@TABLE(style="column-N-background-color:#112233")\n'
        '| 項目 |\n| --- |\n| 値 |'
    )
    assert [issue.message_key for issue in lint_marker_styles(source)] == [
        "marker_style_lint.invalid_style"
    ]
    assert not lint_marker_styles(source.replace("column-N-", "column-1-"))


def test_markdown_mode_uses_style_linter_without_flagging_valid_marker(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    from editor.edit_mode import EditMode
    from main import MainWindow

    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    valid = '@@@INFO(style="")\n本文\n@@@END\n@@@BOX(style="color:#112233")\n本文\n@@@END'
    assert not window._lint_source_for_mode(valid, EditMode.MARKDOWN)
    invalid = valid.replace("color:#112233", "color:wrong")
    issue = next(
        issue for issue in window._lint_source_for_mode(invalid, EditMode.MARKDOWN)
        if issue.message_key == "marker_style_lint.invalid_style"
    )
    assert "color の値が不正" in window._html_typo_lint_message_text(issue)
    table_issue, = lint_marker_styles('@@@TABLE(style="")\n本文')
    assert "見出し行と区切り行" in window._html_typo_lint_message_text(table_issue)
    window.translator.set_language("en")
    assert window._html_typo_lint_message_text(issue).startswith("Invalid @@@ style:")
    window.close()
