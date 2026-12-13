"""Default frame positioning is centered without centering its contents."""

import json
from html.parser import HTMLParser
from pathlib import Path

from editor.edit_mode import EditMode
from editor.frame_layout import CONTENT_FRAME_OPEN, frame_outer_style, wrap_frame_html
from editor.heading_outline import parse_headings
from editor.toc_builder import build_toc_plan
from search.css_lint import parse_inline_style_values
from settings.settings_manager import SettingsManager


class FirstFrame(HTMLParser):
    def __init__(self, source: str) -> None:
        super().__init__()
        self.style: dict[str, str] = {}
        self.feed(source)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.get_starttag_text() == CONTENT_FRAME_OPEN:
            return
        if not self.style and tag in {'div', 'pre', 'nav'}:
            self.style = parse_inline_style_values(dict(attrs).get('style') or '') or {}


def test_default_outer_position_and_explicit_left_right() -> None:
    center = parse_inline_style_values(frame_outer_style())
    assert center is not None
    assert center == {'text-align': 'center', 'margin': '1.5em 0 2em 0'}
    for alignment in ('left', 'right'):
        style = parse_inline_style_values(frame_outer_style(alignment, '2em 0 3em 0'))
        assert style is not None
        assert style['text-align'] == alignment
        assert style['margin'] == '2em 0 3em 0'


def test_toc_is_centered_and_keeps_left_aligned_hierarchy() -> None:
    source = '<h2>Example</h2><h3>Detail</h3>'
    plan = build_toc_plan(source, parse_headings(source, EditMode.HTML), [0, 1], EditMode.HTML, 'level')
    style = FirstFrame(plan.preview).style
    assert 'margin' not in style
    assert style['margin-left'] == style['margin-right'] == 'auto'
    assert style['width'] == 'fit-content'
    assert 'text-align' not in style  # Inherits left alignment from the article container.
    assert 'padding-left: 1.5em' in plan.preview


def test_all_bundled_frame_templates_have_explicit_centering() -> None:
    count = 0
    for name in ('markdown_dict.json', 'wordpress_html_dict.json', 'paragraph_insert_dict.json'):
        data = json.loads((Path('dictionaries') / name).read_text(encoding='utf-8'))

        def walk(value: object) -> None:
            nonlocal count
            if isinstance(value, list):
                for item in value:
                    walk(item)
            elif isinstance(value, dict):
                label = str(value.get('label_key', ''))
                is_frame = (label.startswith('tag.markdown.policy.frame_') or label.endswith('_frame_block')
                            or label == 'tag.wordpress.html_code_box' or value.get('content_transform') in {'code', 'decorated'})
                for key, item in value.items():
                    if is_frame and key in {'template', 'replacement'} and isinstance(item, str) and 'border:' in item:
                        assert item.count(CONTENT_FRAME_OPEN) == 1
                        style = FirstFrame(item).style
                        if style:
                            count += 1
                            assert style['display'] == 'block'
                            assert style['width'] == 'fit-content'
                            assert style['max-width'] == '100%'
                            assert style['box-sizing'] == 'border-box'
                            assert 'margin' not in style
                            assert style['margin-left'] == style['margin-right'] == 'auto'
                            assert 'text-align' not in style
                    elif isinstance(item, (dict, list)):
                        walk(item)

        walk(data)
    assert count == 12


def test_existing_explicit_frame_preference_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / 'config.json'
    manager = SettingsManager(path)
    assert manager.load().frame_alignment == 'center'
    path.write_text('{"frame_alignment":"left"}', encoding='utf-8')
    assert manager.load().frame_alignment == 'left'


def test_container_keeps_body_placeholders_and_wordpress_boundaries() -> None:
    for source in ('<nav>目次</nav>', '\n\n<pre>{selection}{cursor}</pre>\n\n',
                   '<!-- wp:html -->\n<div>{selection}{cursor}</div>\n<!-- /wp:html -->'):
        result = wrap_frame_html(source)
        assert result.count(CONTENT_FRAME_OPEN) == 1
        without_open = result.replace(CONTENT_FRAME_OPEN + '\n', '', 1)
        before_close, _, after_close = without_open.rpartition('\n</div>')
        assert before_close + after_close == source
        assert wrap_frame_html(result) == result
        assert result.count('{cursor}') == source.count('{cursor}')
        assert result.count('<!-- wp:html -->') == source.count('<!-- wp:html -->')


def test_configured_container_updates_existing_wrapper_without_nesting() -> None:
    source = '<!-- wp:html -->\n<div>{selection}{cursor}</div>\n<!-- /wp:html -->'
    result = wrap_frame_html(wrap_frame_html(source), alignment='right', spacing='2em 0 3em 0')
    assert result.count('<div') == 2
    assert 'text-align: right; margin: 2em 0 3em 0;' in result
    assert wrap_frame_html(result, alignment='right', spacing='2em 0 3em 0') == result


def test_toc_container_retains_anchors_and_only_adds_one_outer_div() -> None:
    for mode in (EditMode.HTML, EditMode.WORDPRESS):
        source = ('<h2 id="existing">Example</h2>' if mode is EditMode.HTML else
                  '<!-- wp:heading {"anchor":"existing"} -->\n<h2 id="existing">Example</h2>\n<!-- /wp:heading -->')
        plan = build_toc_plan(source, parse_headings(source, mode), [0], mode, 'auto')
        assert plan.preview.count(CONTENT_FRAME_OPEN) == 1
        assert '<a href="#existing">Example</a>' in plan.preview
        assert plan.preview.index(CONTENT_FRAME_OPEN) < plan.preview.index('<nav ')
        assert '</nav>\n</div>' in plan.preview
