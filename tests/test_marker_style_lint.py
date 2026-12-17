"""@@@style の共通辞書によるMarkdown診断を確認します。"""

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
