"""JSON pair colors and per-language settings must remain display-only."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from dialogs.options_dialog import OptionsDialog
from editor.edit_mode import EditMode
from editor.json_syntax import json_syntax_spans
from editor.syntax_colors import normalize_syntax_profiles, syntax_palette
from editor.text_editor import JsonBlockData, TextEditor
from localization.translator import Translator
from main import MainWindow
from settings.settings_manager import EditorSettings, SettingsManager


@pytest.fixture
def app() -> QApplication:
    application = QApplication.instance() or QApplication([])
    assert isinstance(application, QApplication)
    return application


def color(editor: TextEditor, line: int, position: int) -> str | None:
    block = editor.document().findBlockByNumber(line)
    offset = len(block.text()[:position].encode('utf-16-le')) // 2
    for span in block.layout().formats():
        if span.start <= offset < span.start + span.length:
            return span.format.foreground().color().name()
    return None


def test_lexer_strings_arrays_split_keys_and_mismatched_brackets() -> None:
    spans, state = json_syntax_spans('{ "key"')
    assert spans[-1][2] == 'key'
    spans, state = json_syntax_spans(': ["{\\\"x\\\"}", {"v":true}],', state)
    assert [role for _, _, role in spans].count('key') == 1
    spans, state = json_syntax_spans('"second": null}', state)
    assert spans[0][2] == 'key'
    assert not state
    spans, _ = json_syntax_spans('[}')
    assert spans[-1][2] == 'error'
    spans, _ = json_syntax_spans('"unclosed')
    assert spans[-1][2] == 'error'


def test_json_colors_and_utf16_preserve_text_and_dirty_state(app: QApplication) -> None:
    editor = TextEditor()
    source = '{\n  "😀": {"s":"{}[]", "n":42, "b":true},\n  "items": [null, {}]\n}'
    editor.setPlainText(source)
    editor.document().setModified(False)
    editor.set_edit_mode(EditMode.JSON, False)
    palette = syntax_palette('standard')
    assert color(editor, 0, 0) == color(editor, 3, 0) == palette['bracket0']
    line = source.splitlines()[1]
    assert color(editor, 1, line.index('{')) == color(editor, 1, line.rindex('}')) == palette['bracket1']
    assert color(editor, 1, line.index('"s"')) == palette['key']
    assert color(editor, 1, line.index('{}[]')) == palette['string']
    assert color(editor, 1, line.index('42')) == palette['number']
    assert color(editor, 1, line.index('true')) == palette['literal']
    for profile in ('vivid', 'off', 'standard'):
        editor.set_syntax_profiles({'json': profile})
        assert editor.toPlainText() == source
        assert not editor.document().isModified()
        assert not editor.document().isUndoAvailable()
        if profile == 'off':
            assert all(not editor.document().findBlockByNumber(i).layout().formats() for i in range(4))


def test_incremental_container_state_updates_later_lines(app: QApplication) -> None:
    editor = TextEditor()
    editor.set_edit_mode(EditMode.JSON, False)
    editor.setPlainText('{\n "a": {\n "x": 1\n }\n}')
    app.processEvents()
    assert color(editor, 3, 1) == syntax_palette('standard')['bracket1']
    cursor = editor.textCursor()
    block = editor.document().findBlockByNumber(1)
    cursor.setPosition(block.position())
    cursor.setPosition(block.position() + len(block.text()), QTextCursor.MoveMode.KeepAnchor)
    cursor.removeSelectedText()
    app.processEvents()
    assert color(editor, 3, 1) == syntax_palette('standard')['bracket0']
    assert color(editor, 4, 0) == syntax_palette('standard')['error']
    editor.undo()
    app.processEvents()
    assert color(editor, 3, 1) == syntax_palette('standard')['bracket1']
    data = editor.document().findBlockByNumber(2).userData()
    assert isinstance(data, JsonBlockData)
    editor.set_edit_mode(EditMode.WORDPRESS, False)
    assert editor.document().findBlockByNumber(2).userData() is None


@pytest.mark.parametrize('profile', ['standard', 'vivid', 'off'])
def test_script_profile_does_not_override_json_choice(app: QApplication, profile: str) -> None:
    editor = TextEditor()
    editor.setPlainText('const n = "hello"; // comment')
    editor.set_edit_mode(EditMode.JAVASCRIPT, False)
    editor.set_syntax_profiles({'json':'off', 'javascript':profile})
    assert bool(editor.document().firstBlock().layout().formats()) == (profile != 'off')
    editor.set_edit_mode(EditMode.JSON, False)
    assert not editor.document().firstBlock().layout().formats()


def test_dark_background_refreshes_colors_without_changing_text(app: QApplication) -> None:
    editor = TextEditor()
    editor.set_edit_mode(EditMode.JSON, False)
    editor.setPlainText('{"s":"x"}')
    before = color(editor, 0, 1)
    editor.set_editor_colors(background_color='#202124', text_color='#eeeeee', html_tag_color='#82b1ff')
    assert color(editor, 0, 1) == syntax_palette('standard', '#202124')['key']
    assert color(editor, 0, 1) != before
    assert editor.toPlainText() == '{"s":"x"}'


def test_profiles_roundtrip_validation_and_independent_default(tmp_path: Path) -> None:
    manager = SettingsManager(tmp_path / 'config.json')
    profiles = {'json':'off', 'javascript':'vivid', 'future_lang':'standard'}
    manager.save(**asdict(EditorSettings(syntax_color_profiles=profiles)))
    assert manager.load().syntax_color_profiles == profiles
    assert normalize_syntax_profiles({'json':1, 'javascript':'invalid', '../x':'off'}) == {}
    assert normalize_syntax_profiles([]) == {}
    assert EditorSettings().syntax_color_profiles is not EditorSettings().syntax_color_profiles


@pytest.mark.parametrize('background', ['#ffffff', '#202124'])
@pytest.mark.parametrize('profile', ['standard', 'vivid'])
def test_bracket_palette_is_distinct_and_readable(profile: str, background: str) -> None:
    from PySide6.QtGui import QColor

    def luminance(value: str) -> float:
        color_value = QColor(value)
        components = (color_value.redF(), color_value.greenF(), color_value.blueF())
        linear = [part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in components]
        return sum(weight * part for weight, part in zip((0.2126, 0.7152, 0.0722), linear, strict=True))

    palette = syntax_palette(profile, background)
    colors = [palette[f'bracket{index}'] for index in range(6)]
    assert len(set(colors)) == 6
    other = syntax_palette('vivid' if profile == 'standard' else 'standard', background)
    assert all(palette[f'bracket{index}'] != other[f'bracket{index}'] for index in range(6))
    base = luminance(background)
    for value in colors:
        foreground = luminance(value)
        assert (max(base, foreground) + 0.05) / (min(base, foreground) + 0.05) >= 4.5, value


@pytest.mark.parametrize('mode', [EditMode.JSON, EditMode.JSONL])
@pytest.mark.parametrize('profile', ['standard', 'vivid'])
def test_nested_sibling_pairs_keep_same_level_color_without_editing(
    app: QApplication, mode: EditMode, profile: str,
) -> None:
    editor = TextEditor()
    record = '{ "emoji": "😀{}", "a": { "child": { "v": 1 } }, "b": { "v": 2 } }'
    source = record + ('\n' + record if mode is EditMode.JSONL else '')
    editor.setPlainText(source)
    editor.document().setModified(False)
    editor.set_edit_mode(mode, False)
    editor.set_syntax_profiles({'json': profile})
    palette = syntax_palette(profile)
    for line in range(2 if mode is EditMode.JSONL else 1):
        opening = record.index('{', record.index('"a"'))
        closing = record.index('}', record.index('"v": 1')) + 2
        sibling = record.index('{', record.index('"b"'))
        assert color(editor, line, opening) == color(editor, line, sibling) == palette['bracket1']
        assert color(editor, line, closing) == palette['bracket1']
        assert color(editor, line, record.index('{', record.index('"child"'))) == palette['bracket2']
        assert color(editor, line, 0) == color(editor, line, len(record) - 1) == palette['bracket0']
    for selected_profile in ('off', 'standard', 'vivid'):
        editor.set_syntax_profiles({'json': selected_profile})
        assert editor.toPlainText() == source
        assert not editor.document().isModified()
        assert not editor.document().isUndoAvailable()


def test_options_keep_cancel_restore_and_future_profiles(app: QApplication) -> None:
    translator = Translator(Path('resources'), 'ja')
    settings = EditorSettings(syntax_color_profiles={'json':'off', 'future':'vivid'})
    dialog = OptionsDialog(translator, settings)
    widget = dialog.syntax_colors_widget
    assert dialog.tabs.tabText(dialog.tabs.count() - 1) == '言語別配色'
    assert widget.combos['json'].currentData() == 'off'
    widget.combos['json'].setCurrentIndex(widget.combos['json'].findData('vivid'))
    assert dialog.values().syntax_color_profiles == {'json':'vivid', 'future':'vivid'}
    dialog.reject()
    assert settings.syntax_color_profiles == {'json':'off', 'future':'vivid'}
    dialog.restore_defaults_button.click()
    assert dialog.values().syntax_color_profiles == {}


def test_main_options_apply_new_tabs_restore_and_tree_colors(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = SettingsManager(tmp_path / 'config.json')
    window = MainWindow(settings_path=manager.settings_path, restore_unsaved_backup=False)
    window.editor.setPlainText('{"s":"x"}')
    window._set_edit_mode(EditMode.JSON)
    panel = window.heading_outline.json_panel
    item = next(item for item, node in panel.nodes.items() if node.path == '$["s"]')
    panel.tree.setCurrentItem(item)
    panel.value_edit.setPlainText('draft')

    def accept(dialog: OptionsDialog) -> int:
        combo = dialog.syntax_colors_widget.combos['json']
        combo.setCurrentIndex(combo.findData('vivid'))
        return OptionsDialog.DialogCode.Accepted

    monkeypatch.setattr(OptionsDialog, 'exec', accept)
    window.show_options_dialog()
    assert window.syntax_color_profiles == {'json':'vivid'}
    assert panel.value_edit.toPlainText() == 'draft'
    assert panel.tree.currentItem() is item
    assert item.foreground(0).color().name() == syntax_palette('vivid')['key']
    assert color(window.editor, 0, 1) == syntax_palette('vivid')['key']
    assert manager.load().syntax_color_profiles == {'json':'vivid'}
    new_editor = window._create_editor_tab()
    window._set_edit_mode(EditMode.JSON)
    new_editor.setPlainText('{"s":"new"}')
    assert color(new_editor, 0, 1) == syntax_palette('vivid')['key']
    restored = MainWindow(settings_path=manager.settings_path, restore_unsaved_backup=False)
    assert restored.syntax_color_profiles == {'json':'vivid'}
