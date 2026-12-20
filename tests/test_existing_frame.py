"""Existing frame editing must preserve the source outside the chosen CSS."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit

from dialogs.frame_design_dialog import FrameDesignDialog
from editor.edit_mode import EditMode
from editor.existing_frame import FrameEdit, find_existing_frame
from editor.frame_designer import FrameError
from editor.frame_style_edit import FrameStyle
from main import MainWindow


def _apply(source: str, edits: tuple[FrameEdit, ...]) -> str:
    for edit in reversed(edits):
        source = source[:edit.start] + edit.text + source[edit.end:]
    return source


def test_wp_frame_preserves_both_divs_comments_entities_and_unknown_css() -> None:
    source = (
        '<!-- wp:html -->\n<div style="text-align: center; margin: 1.5em 0;">\n'
        '<div id="main" data-value="x > y" style=\'/* keep */ BORDER:2px dashed #123456 !IMPORTANT;'
        ' --data: &quot;A;B/*C*/&quot;; color:#222222; color: #002233 !important;'
        ' display:inline-block; width:fit-content;\'>\n'
        '🙂 本文 <strong>タグ</strong><br>\n</div>\n</div>\n<!-- /wp:html -->'
    )
    point = source.index("本文")
    target = find_existing_frame(source, point, point, EditMode.WORDPRESS)
    assert target is not None and target.outer is not None
    assert target.design.alignment == "center"
    assert target.edits(source, target.design) == ()
    design = replace(target.design, fields=target.design.fields | {"color": "#884422"}, alignment="right")
    design = design.update_borders(3, color="#556677")
    updated = _apply(source, target.edits(source, design))
    assert updated == (
        source.replace("text-align: center", "text-align: right")
        .replace("color: #002233", "color: #884422")
        .replace(" width:fit-content;'", " width:fit-content; border-left-color: #556677 !important;'")
    )
    reloaded = find_existing_frame(updated, updated.index("本文"), updated.index("本文"), EditMode.WORDPRESS)
    assert reloaded is not None
    assert reloaded.design.borders[3].color == "#556677"
    assert reloaded.design.borders[1] == target.design.borders[1]


def test_css_uses_important_order_and_preserves_existing_shorthand() -> None:
    style = FrameStyle("padding-left: 4px; padding: 2px!important; padding-left: 8px;")
    assert style.render({"padding": "10px"}) == "padding-left: 4px; padding: 10px!important; padding-left: 8px;"
    with pytest.raises(FrameError, match="existing_clear"):
        style.render({"padding": ""})
    scrolling = FrameStyle("overflow-x: auto; overflow-y: scroll !important;")
    assert scrolling.render({"overflow": "visible", "overflow-x": "hidden"}) == (
        "overflow-x: auto; overflow-y: scroll !important; overflow: visible !important; overflow-x: hidden !important;"
    )
    with pytest.raises(FrameError, match="existing_style"):
        FrameStyle("color:#112233;&#1;padding:2px", '"')


def test_core_wordpress_block_stays_outside_the_html_edit_scope() -> None:
    source = '<!-- wp:code --><pre class="wp-block-code"><code>body</code></pre><!-- /wp:code -->'
    point = source.index("body")
    with pytest.raises(FrameError, match="existing_core"):
        find_existing_frame(source, point, point, EditMode.WORDPRESS)


def test_choose_inner_at_caret_or_outer_by_selecting_its_opening_tag() -> None:
    source = '<div style="border:1px solid #112233"><div style="padding:8px">body</div></div>'
    opening_end = source.index(">") + 1
    point = source.index("body")
    nearest = find_existing_frame(source, point, point, EditMode.HTML)
    selected = find_existing_frame(source, 0, opening_end, EditMode.HTML)
    assert nearest is not None and selected is not None
    assert nearest.start == opening_end and selected.start == 0
    updated = _apply(source, selected.edits(source, selected.design.update_borders(0, width=6)))
    assert updated == source.replace("#112233\">", '#112233; border-top-width: 6px;">', 1)


@pytest.mark.parametrize(
    ("tag", "original", "property_name", "next_value"),
    [("nav", "display:flex; gap:1em", "gap", "2em"),
     ("pre", "white-space:pre;overflow-x:auto", "overflow-x", "scroll"),
     ("section", "padding:8px", "padding", "10px")],
)
def test_supported_elements_keep_their_tag_type(
    tag: str, original: str, property_name: str, next_value: str,
) -> None:
    source = f'<{tag} class="keep" style="{original}"><code>sample</code></{tag}>'
    point = source.index("sample")
    target = find_existing_frame(source, point, point, EditMode.WORDPRESS)
    assert target is not None
    design = replace(target.design, fields=target.design.fields | {property_name: next_value})
    previous = target.design.fields[property_name]
    result = _apply(source, target.edits(source, design))
    assert result == source.replace(f"{property_name}:{previous}", f"{property_name}:{next_value}")


def test_selected_element_without_style_adds_only_style_attribute() -> None:
    source = '<nav aria-label="Navigation">content</nav>'
    target = find_existing_frame(source, 0, len(source), EditMode.HTML)
    assert target is not None
    design = replace(target.design, fields=target.design.fields | {"display": "flex"})
    assert _apply(source, target.edits(source, design)) == (
        '<nav aria-label="Navigation" style="display: flex;">content</nav>'
    )


def test_markdown_updates_opening_marker_only_and_ignores_fenced_examples() -> None:
    source = (
        '```text\n@@@WARNING\nfake\n@@@END\n```\n'
        '  @@@INFO(style="color:#123456; border-left-width:8px; padding: 4px") \n'
        '**本分**\n\n```text\n@@@END\n```\n@@@END(style="")\ntrailing line\n'
    )
    assert find_existing_frame(source, source.index("fake"), source.index("fake"), EditMode.MARKDOWN) is None
    point = source.index("本分")
    target = find_existing_frame(source, point, point, EditMode.MARKDOWN)
    assert target is not None and target.role == "INFO" and target.design.borders[3].width == 8
    design = replace(target.design, fields=target.design.fields | {"padding": "16px"})
    assert _apply(source, target.edits(source, design)) == source.replace("padding: 4px", "padding: 16px")
    with pytest.raises(FrameError, match="markdown_style"):
        target.edits(source, design.update_borders(2, width=6))


def test_unstyled_markdown_marker_gets_only_changed_property() -> None:
    source = "@@@BOX\nbody\n@@@END\n"
    target = find_existing_frame(source, 8, 8, EditMode.MARKDOWN)
    assert target is not None
    design = replace(target.design, fields=target.design.fields | {"padding": "20px"})
    assert _apply(source, target.edits(source, design)) == '@@@BOX(style="padding: 20px;")\nbody\n@@@END\n'


@pytest.mark.parametrize("mode", [EditMode.MARKDOWN, EditMode.WORDPRESS])
def test_context_menu_opens_existing_frame_and_undo_preserves_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: EditMode,
) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    window._set_edit_mode(mode)
    source = (
        "@@@INFO\n🙂body\n@@@END"
        if mode == EditMode.MARKDOWN
        else '<!-- wp:html -->\n<p>🙂</p><pre style="padding:1px">body</pre>\n<!-- /wp:html -->'
    )
    window.editor.setPlainText(source)
    cursor = QTextCursor(window.editor.document())
    cursor.setPosition(window.editor.text_position_to_cursor_position(source.index("body")))
    window.editor.setTextCursor(cursor)

    def run(dialog: FrameDesignDialog) -> QDialog.DialogCode:
        assert dialog.existing is not None and not dialog.apply_button.isEnabled()
        padding = dialog.fields["padding"]
        assert isinstance(padding, QLineEdit)
        padding.setText("20px")
        assert dialog.apply_button.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(FrameDesignDialog, "exec", run)
    menu = window._create_editor_context_menu()
    assert window.frame_designer_action in menu.actions()
    window.frame_designer_action.trigger()
    assert "body" in window.editor.toPlainText() and "20px" in window.editor.toPlainText()
    window.editor.undo()
    assert window.editor.toPlainText() == source
