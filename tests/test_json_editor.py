"""General JSON navigation, strict errors, occurrence edits and regressions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from editor.edit_mode import EditMode, resolve_edit_mode
from editor.json_structure import format_json, parse_json_structure
from main import MainWindow


@pytest.fixture
def window(tmp_path: Path) -> MainWindow:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    return MainWindow(settings_path=tmp_path / "config.json", restore_unsaved_backup=False)


@pytest.mark.parametrize("source", [
    '{"x":1', '{"x":1,}', '{"x":1 "y":2}', '[1,2}', '{x:1}',
    '{"x":"unterminated}', '[1,,2]', 'true false', 'NaN', 'Infinity', '-Infinity',
])
def test_invalid_json_rejected(source: str) -> None:
    with pytest.raises(json.JSONDecodeError):
        parse_json_structure(source)


@pytest.mark.parametrize("source", ['null', 'true', '123e400', '"hello"', '[]', '{}', '[1,"x",false]'])
def test_root_types_and_number_tokens(source: str) -> None:
    parsed = parse_json_structure(source)
    output = format_json(source, parsed.root)
    assert parse_json_structure(output).root.kind == parsed.root.kind
    if source == '123e400':
        assert output == source


def test_ranges_paths_duplicates_and_limits() -> None:
    source = '{"a.b": [{"日本語😀": "<b>\\n</b>"}], "a.b": 1}'
    parsed = parse_json_structure(source)
    assert parsed.duplicates
    node = parsed.root.children[0].children[0].children[0]
    assert node.path == '$["a.b"][0]["日本語😀"]'
    assert json.loads(source[node.start:node.end]) == '<b>\n</b>'
    assert len(parse_json_structure(format_json(source, parsed.root)).root.children) == 2
    with pytest.raises(ValueError, match="nesting"):
        parse_json_structure('[' * 101 + '0' + ']' * 101)
    with pytest.raises(ValueError, match="characters"):
        parse_json_structure(' ' * 1_000_001)
    with pytest.raises(ValueError, match="items"):
        parse_json_structure('[' + ','.join('0' for _ in range(20_000)) + ']')


def select_path(window: MainWindow, path: str) -> None:
    panel = window.heading_outline.json_panel
    item = next(item for item, node in panel.nodes.items() if node.path == path)
    panel.tree.setCurrentItem(item)


def test_mode_panel_and_context_without_modification(window: MainWindow) -> None:
    editor = window.editor
    source = '{"standard_table":{"cell_style":{"td":"padding:5px 10px;"}}}'
    editor.setPlainText(source)
    editor.document().setModified(False)
    window._set_current_file_state(Path("table_block_templates.JSON"))
    assert resolve_edit_mode(EditMode.AUTO, Path("x.JSON")) is EditMode.JSON
    panel = window.heading_outline.json_panel
    assert panel.structure is not None
    assert not panel.isHidden()
    assert window.heading_outline.tree.isHidden()
    assert window._tag_groups_for_active_mode() == ()
    actions = [a.text() for a in window._create_editor_context_menu().actions()]
    assert window.translator.text("json.validate") in actions
    select_path(window, '$["standard_table"]["cell_style"]["td"]')
    panel.jump_selected()
    panel.locate_cursor()
    assert editor.toPlainText() == source
    assert not editor.document().isModified()
    window._set_edit_mode(EditMode.WORDPRESS)
    assert panel.editor is None
    assert panel.isHidden()
    assert not window.heading_outline.tree.isHidden()
    assert editor.toPlainText() == source


def test_value_edit_preserves_other_occurrences_utf16_and_undo(window: MainWindow) -> None:
    editor = window.editor
    source = '{ "emoji": "😀", "a": "same",\n  "nested": { "b": "same" }, "number":1e+03 }'
    editor.setPlainText(source)
    window._set_edit_mode(EditMode.JSON)
    panel = window.heading_outline.json_panel
    select_path(window, '$["nested"]["b"]')
    panel.jump_selected()
    assert editor.textCursor().selectedText() == '"same"'
    value = '<span class="x">😀\n&lt;br&gt;\\</span>'
    panel.value_edit.setPlainText(value)
    panel.apply_value()
    expected = source.replace('"b": "same"', '"b": ' + json.dumps(value, ensure_ascii=False))
    assert editor.toPlainText() == expected
    editor.undo()
    assert editor.toPlainText() == source
    editor.redo()
    assert editor.toPlainText() == expected
    panel.format_document()
    assert '1e+03' in editor.toPlainText()
    editor.undo()
    assert editor.toPlainText() == expected


def test_invalid_input_error_jump_recovery_and_duplicates(window: MainWindow) -> None:
    window._set_edit_mode(EditMode.JSON)
    editor = window.editor
    panel = window.heading_outline.json_panel
    source = '{\n "😀":1,\n}'
    editor.setPlainText(source)
    # 3.12 points at the closing brace; 3.14 points at the trailing comma.
    with pytest.raises(json.JSONDecodeError) as caught:
        json.loads(source)
    expected = caught.value
    assert panel.structure is None
    assert not panel.error_button.isHidden()
    assert not panel.apply_button.isEnabled()
    assert f'{expected.lineno}行 {expected.colno}列' in panel.status.text()
    assert panel.error_position == expected.pos
    panel.jump_error()
    assert editor.textCursor().blockNumber() == expected.lineno - 1
    assert editor.textCursor().position() == len(source[:expected.pos].encode('utf-16-le')) // 2
    editor.setPlainText('{"x":1,"x":2}')
    assert panel.structure is not None and panel.structure.duplicates
    select_path(window, '$["x"]')
    assert not panel.apply_button.isEnabled()
    before = editor.toPlainText()
    panel.format_document()
    panel.apply_value()
    assert editor.toPlainText() == before
    editor.setPlainText('{"x":2}')
    select_path(window, '$["x"]')
    panel.value_edit.setPlainText('"2"')
    panel.apply_value()
    assert editor.toPlainText() == '{"x":2}'
    panel.value_edit.setPlainText('3')
    panel.cancel_button.click()
    assert panel.value_edit.toPlainText() == '2'


def test_tab_switch_and_source_changes_invalidate_drafts(window: MainWindow) -> None:
    first = window.editor
    first.setPlainText('{"a":"old"}')
    window._set_edit_mode(EditMode.JSON)
    panel = window.heading_outline.json_panel
    select_path(window, '$["a"]')
    panel.value_edit.setPlainText('draft')
    second = window._create_editor_tab()
    second.setPlainText('{"a":"second"}')
    window._set_edit_mode(EditMode.JSON)
    panel.apply_value()
    assert second.toPlainText() == '{"a":"second"}'
    window.tab_widget.setCurrentIndex(0)
    assert panel.editor is first
    assert first.toPlainText() == '{"a":"old"}'
    select_path(window, '$["a"]')
    panel.value_edit.setPlainText('stale')
    first.insertPlainText(' ')
    panel.apply_value()
    assert 'stale' not in first.toPlainText()


def test_large_document_manual_refresh_and_no_caret_reparse(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    from dialogs import json_outline_panel

    original = json_outline_panel.parse_json_structure
    calls = 0

    def track(source: str):
        nonlocal calls
        calls += 1
        return original(source)

    monkeypatch.setattr(json_outline_panel, "parse_json_structure", track)
    window._set_edit_mode(EditMode.JSON)
    panel = window.heading_outline.json_panel
    source = '{"long":"' + 'x' * 100_000 + '"}'
    window.editor.setPlainText(source)
    assert panel.structure is None
    assert window.translator.text("json.manual_update") == panel.status.text()
    before = calls
    panel.refresh()
    assert panel.structure is not None
    assert calls == before + 1
    before = calls
    select_path(window, '$["long"]')
    panel.jump_selected()
    panel.locate_cursor()
    assert calls == before
    window._set_edit_mode(EditMode.TEXT)
    window.editor.insertPlainText('not JSON')
    assert calls == before


def test_saved_value_and_language_switch(window: MainWindow, tmp_path: Path) -> None:
    window.editor.setPlainText('{"css":"padding:0;","enabled":true}')
    window._set_edit_mode(EditMode.JSON)
    panel = window.heading_outline.json_panel
    select_path(window, '$["css"]')
    panel.value_edit.setPlainText('padding:5px 10px;')
    panel.apply_value()
    save_file_path = tmp_path / 'templates.json'
    assert window._save_to_path(save_file_path)
    assert json.loads(save_file_path.read_text(encoding='utf-8')) == {
        'css': 'padding:5px 10px;', 'enabled': True,
    }
    window.set_language('en')
    assert window.heading_outline.windowTitle() == 'JSON Structure Editor'
    assert panel.apply_button.text() == 'Apply value'
    window._set_edit_mode(EditMode.WORDPRESS)
    assert window.heading_outline.windowTitle() == window.translator.text('heading_outline.title')
