"""カスタム表の幅・配置と既存セル内容の保持を確認する。"""

from html.parser import HTMLParser

from editor.wordpress_markdown_converter import convert_markdown_tables_to_custom_html
from search.css_lint import parse_inline_style_values


def test_cells_use_requested_defaults_and_keep_explicit_content() -> None:
    source = ('<!-- wp:table -->\n<figure class="wp-block-table"><table class="has-fixed-layout" '
              'style="width:100%;table-layout:fixed"><thead><tr><th>見出し</th></tr></thead>'
              '<tbody><tr><td colspan="2" style="padding:20px;padding-top:30px;background-color:#123456;">'
              '<a href="https://example.com/?a=1&amp;b=2">長い内容</a><br><code>&lt;br&gt;</code>'
              '</td></tr></tbody></table></figure>\n<!-- /wp:table -->')
    result = convert_markdown_tables_to_custom_html(source)
    tags: dict[str, dict[str, str | None]] = {}

    class Parser(HTMLParser):
        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            tags[tag] = dict(attrs)

    Parser().feed(result)
    for tag in ("th", "td"):
        style = parse_inline_style_values(tags[tag]["style"] or "")
        assert style is not None
        assert style["padding"] == "5px 10px"
        assert style["vertical-align"] == "middle"
        assert style["font-weight"] == "bold"
        assert style["text-align"] == ("center" if tag == "th" else "left")
        assert style["white-space"] == "nowrap"
        assert "padding-top" not in style
    assert 'colspan="2"' in result
    assert "background-color:#123456;" in result
    assert '<a href="https://example.com/?a=1&amp;b=2">長い内容</a><br><code>&lt;br&gt;</code>' in result
    assert "has-fixed-layout" not in result
    table_style = parse_inline_style_values(tags["table"]["style"] or "")
    assert table_style is not None
    assert table_style["width"] == "max-content" and table_style["table-layout"] == "auto"
    assert result.count("<!-- wp:html -->") == result.count("<!-- /wp:html -->") == 1
