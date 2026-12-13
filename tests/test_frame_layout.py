"""Default frame positioning is centered without centering its contents."""

import json
from html.parser import HTMLParser
from pathlib import Path

from editor.edit_mode import EditMode
from editor.frame_layout import frame_outer_style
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
        if not self.style and tag in {'div', 'pre', 'nav'}:
            self.style = parse_inline_style_values(dict(attrs).get('style') or '') or {}


def test_default_outer_position_and_explicit_left_right() -> None:
    center = parse_inline_style_values(frame_outer_style())
    assert center is not None
    assert center['display'] == 'block'
    assert center['width'] == 'fit-content'
    assert center['max-width'] == '100%'
    assert center['box-sizing'] == 'border-box'
    assert center['margin-left'] == center['margin-right'] == 'auto'
    assert center['text-align'] == 'left'
    for alignment, left, right in [('left', '0', 'auto'), ('right', 'auto', '0')]:
        style = parse_inline_style_values(frame_outer_style(alignment, '2em 0 3em 0'))
        assert style is not None
        assert (style['margin-left'], style['margin-right']) == (left, right)
        assert style['margin'] == '2em 0 3em 0'


def test_toc_is_centered_and_keeps_left_aligned_hierarchy() -> None:
    source = '<h2>Example</h2><h3>Detail</h3>'
    plan = build_toc_plan(source, parse_headings(source, EditMode.HTML), [0, 1], EditMode.HTML, 'level')
    style = FirstFrame(plan.preview).style
    assert style['margin'] == '1.5em auto'
    assert style['width'] == 'fit-content'
    assert style['text-align'] == 'left'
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
                        style = FirstFrame(item).style
                        if style:
                            count += 1
                            assert style['display'] == 'block'
                            assert style['width'] == 'fit-content'
                            assert style['max-width'] == '100%'
                            assert style['box-sizing'] == 'border-box'
                            assert 'auto' in style['margin']
                            assert style['text-align'] == 'left'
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
