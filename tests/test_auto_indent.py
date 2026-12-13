"""Manual formatting preserves data, raw HTML regions, selections and undo."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox

from dialogs.options_dialog import OptionsDialog
from editor.auto_indent import IndentError, indentation_edits
from editor.edit_mode import EditMode, resolve_edit_mode
from localization.translator import Translator
from main import MainWindow
from settings.settings_manager import EditorSettings, SettingsManager


def formatted(source: str, mode: EditMode, width: int = 2, selection: tuple[int, int] | None = None) -> str:
    for edit in reversed(indentation_edits(source, mode, width, selection)):
        source = source[:edit.start] + edit.replacement + source[edit.end:]
    return source


@pytest.fixture
def window(tmp_path: Path) -> MainWindow:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    return MainWindow(settings_path=tmp_path / 'config.json', restore_unsaved_backup=False)


@pytest.mark.parametrize('width', [1, 2, 4, 8])
def test_template_fixture_changes_only_indentation_and_is_idempotent(width: int) -> None:
    source = Path('tests/indent_template_sample.fixture').read_text(encoding='utf-8')
    result = formatted(source, EditMode.WORDPRESS, width)
    assert result != source
    assert [line.lstrip(' \t') for line in result.splitlines()] == [line.lstrip(' \t') for line in source.splitlines()]
    assert (' ' * width + '<!-- wp:group') in result
    assert (' ' * (width * 2) + '<!-- wp:post-title') in result
    assert formatted(result, EditMode.WORDPRESS, width) == result


def test_wrappers_do_not_double_depth_and_plain_text_remains_exact() -> None:
    source = '<!-- wp:group -->\n<div>\n<!-- wp:paragraph -->\n<p>\n\t literal spaces  \n </p>\n<!-- /wp:paragraph -->\n</div>\n<!-- /wp:group -->'
    result = formatted(source, EditMode.WORDPRESS)
    assert result == '<!-- wp:group -->\n<div>\n  <!-- wp:paragraph -->\n  <p>\n\t literal spaces  \n </p>\n  <!-- /wp:paragraph -->\n</div>\n<!-- /wp:group -->'


@pytest.mark.parametrize('body', [
    '<pre>\n  a\n\t b\n<!-- /wp:group -->\n</pre>',
    '<script>\nconst x = "<!-- /wp:group -->";\n</script>',
    '<style>\n pre {white-space: pre}\n</style>',
    '<div style="white-space:pre-wrap">\n  exact\n<div>nested</div>\n</div>',
    '<textarea>\n<!-- wp:fake -->\n</textarea>',
])
def test_raw_and_whitespace_sensitive_html_is_preserved(body: str) -> None:
    source = '<!-- wp:group -->\n<div>\n' + body + '\n</div>\n<!-- /wp:group -->'
    assert body in formatted(source, EditMode.WORDPRESS)


def test_custom_html_body_and_multiline_attribute_values_are_unchanged() -> None:
    body = '<div><pre>\n \t x\n</pre></div>\n<!-- wp:sample /-->'
    source = '<!-- wp:group -->\n<div\n data-value="\n \t preserved\n">\n<!-- wp:html -->\n' + body + '\n<!-- /wp:html -->\n</div>\n<!-- /wp:group -->'
    result = formatted(source, EditMode.WORDPRESS)
    assert body in result
    assert 'data-value="\n \t preserved\n"' in result
    assert '\n  <!-- wp:html -->' in result


@pytest.mark.parametrize('source', [
    '<!-- wp:group -->\n<!-- /wp:columns -->', '<!-- wp:group -->',
    '<!-- wp:group {bad} /-->', '<!-- wp:group -->\n<div>\n<!-- /wp:group -->\n</div>',
    '<div>\n</section>', '<div>', '<!-- wp:group', '<pre>not closed',
    '<!-- wp:paragraph --><p><!-- wp:group --></p><!-- /wp:paragraph -->',
])
def test_invalid_structure_is_refused(source: str) -> None:
    with pytest.raises(IndentError):
        indentation_edits(source, EditMode.WORDPRESS)


def test_html_selection_uses_document_context_and_preserves_other_lines() -> None:
    source = '<div>\r\n<section>\r\n<img src="x"><br>\r\n</section>\r\n</div>\r\n'
    start = source.index('<section>')
    end = source.index('</div>')
    result = formatted(source, EditMode.HTML, 2, (start, end))
    assert result == '<div>\r\n  <section>\r\n    <img src="x"><br>\r\n  </section>\r\n</div>\r\n'
    assert formatted(source, EditMode.HTML, 2, (start + 1, end)).startswith('<div>\r\n<section>')


def test_json_width_selection_large_numbers_and_terminal_newline() -> None:
    assert formatted(' \t {"a":1}', EditMode.JSON) == '{\n  "a": 1\n}'
    source = '{"emoji":"😀","a":{"x":[1e400,"a  b"]},"b":true}\r\n'
    result = formatted(source, EditMode.JSON, 4)
    assert '\r\n    "a": {\r\n        "x": [' in result
    assert '1e400' in result and '"a  b"' in result and result.endswith('\r\n')
    assert formatted(result, EditMode.JSON, 4) == result
    start, end = source.index('{', 1), source.index('},"b"') + 1
    selected = formatted(source, EditMode.JSON, 2, (start, end))
    assert selected.startswith(source[:start]) and selected.endswith(source[end:])
    with pytest.raises(IndentError, match='json_selection'):
        formatted(source, EditMode.JSON, 2, (start + 1, end))
    with pytest.raises(IndentError, match='duplicate'):
        formatted('{"x":1,"x":2}', EditMode.JSON)


def test_jsonl_retains_record_lines_escapes_and_unicode_line_separators() -> None:
    source = ' { "\\u006b" : [1e400,{"x":"a  b\\n😀 end"}] } \r\n [ true , null ]\r\n'
    result = formatted(source, EditMode.JSONL)
    assert result.count('\n') == 2
    assert result == '{ "\\u006b": [ 1e400, { "x": "a  b\\n😀\u2028end" } ] }\r\n[ true, null ]\r\n'
    assert formatted(result, EditMode.JSONL, 8) == result
    first_end = source.index('\r\n')
    assert formatted(source, EditMode.JSONL, 2, (0, first_end)) == result[:result.index('\r\n')] + source[first_end:]
    for name in ('x.jsonl', 'x.NDJSON'):
        assert resolve_edit_mode(EditMode.AUTO, Path(name)) is EditMode.JSONL


@pytest.mark.parametrize('source', ['{"x":1}\n{"x":}', '{}\n\n{}', '{}\n{"x":1,"x":2}', ''])
def test_jsonl_invalid_record_prevents_all_edits(source: str) -> None:
    with pytest.raises(IndentError):
        formatted(source, EditMode.JSONL)


@pytest.mark.parametrize(('source', 'expected'), [
    ('{"key":{"child":{"value":1}}}', '{ "key": { "child": { "value": 1 } } }'),
    ('{"empty":{},"array":[],"nested":[{},[],[1,2]]}',
     '{ "empty": {}, "array": [], "nested": [ {}, [], [ 1, 2 ] ] }'),
    ('{"k":"{ key: [ value ] }","n":-0.125E+100}',
     '{ "k": "{ key: [ value ] }", "n": -0.125E+100 }'),
    ('{}', '{}'), ('[]', '[]'), ('[1,true,null]', '[ 1, true, null ]'),
    ('42', '42'), ('"unchanged  string"', '"unchanged  string"'),
])
def test_jsonl_key_value_spacing_keeps_tokens_and_is_idempotent(source: str, expected: str) -> None:
    result = formatted(source, EditMode.JSONL)
    assert result == expected
    assert json.loads(result) == json.loads(source)
    assert '\n' not in result and '\r' not in result
    assert formatted(result, EditMode.JSONL) == result


@pytest.mark.parametrize('ending', ['\n', '\r\n'])
@pytest.mark.parametrize('terminal_newline', [False, True])
def test_jsonl_records_and_newlines_survive_format_save_reload(
    tmp_path: Path, ending: str, terminal_newline: bool,
) -> None:
    from fileio.file_manager import FileManager

    records = ['{"key":{"child":{"v":1}}}', '{"items":[1,{},[]],"text":"a  b"}']
    source = ending.join(records) + (ending if terminal_newline else '')
    result = formatted(source, EditMode.JSONL)
    assert result.count(ending) == source.count(ending)
    assert result.endswith(ending) == terminal_newline
    assert [json.loads(line) for line in result.split(ending) if line] == [json.loads(line) for line in records]
    manager = FileManager()
    save_file_path = tmp_path / 'records.jsonl'
    manager.save_text(save_file_path, result, newline_code='crlf' if ending == '\r\n' else 'lf')
    assert save_file_path.read_bytes() == result.encode('utf-8')
    with save_file_path.open(encoding='utf-8') as stream:
        assert [json.loads(line) for line in stream] == [json.loads(line) for line in records]
    reloaded = manager.load_text(save_file_path)
    assert formatted(reloaded, EditMode.JSONL) == reloaded


def test_jsonl_selected_record_preserves_unselected_record_and_token_spelling() -> None:
    source = '  {"keep":1} \n {"\\u006b":{"v":1e400},"s":"\\u65e5\\n"} \n'
    start = source.index('\n') + 1
    end = source.rindex('\n')
    result = formatted(source, EditMode.JSONL, selection=(start, end))
    assert result[:start] == source[:start]
    assert result.endswith('\n')
    assert '{ "\\u006b": { "v": 1e400 }, "s": "\\u65e5\\n" }' in result


def test_jsonl_gui_format_save_and_reopen_stays_jsonl(window: MainWindow, tmp_path: Path) -> None:
    source = '{"key":{"child":{"v":1}},"text":"日本語😀"}\n{"next":2}\n'
    editor = window.editor
    editor.setPlainText(source)
    window._set_edit_mode(EditMode.JSONL)
    window.run_auto_indent()
    expected = formatted(source, EditMode.JSONL)
    assert editor.toPlainText() == expected
    save_file_path = tmp_path / 'saved.jsonl'
    window.newline_code = 'lf'
    assert window._save_to_path(save_file_path)
    assert not editor.document().isModified()
    with save_file_path.open(encoding='utf-8') as stream:
        assert [json.loads(line) for line in stream] == [json.loads(line) for line in source.split('\n') if line]
    reopened = window._create_editor_tab(text=window.file_manager.load_text(save_file_path), save_file_path=save_file_path)
    assert window._active_edit_mode() is EditMode.JSONL
    assert reopened.toPlainText() == expected
    editor.undo()
    assert editor.toPlainText() == source
    editor.document().setModified(False)


@pytest.mark.parametrize('mode,source', [
    (EditMode.WORDPRESS, '<!-- wp:group -->\n<div>\n<!-- wp:paragraph --><p>😀</p><!-- /wp:paragraph -->\n</div>\n<!-- /wp:group -->'),
    (EditMode.JSON, '{"x":"😀","a":{"b":1}}'),
    (EditMode.JSONL, '{"x":"😀"}\n { "b":1 }\n'),
])
def test_menu_action_single_undo_redo_and_noop_clean_state(window: MainWindow, mode: EditMode, source: str) -> None:
    editor = window.editor
    editor.setPlainText(source)
    editor.document().setModified(False)
    window._set_edit_mode(mode)
    assert window.options_menu.actions()[-1] is window.auto_indent_action
    assert window.auto_indent_action.isEnabled()
    window.auto_indent_action.trigger()
    result = editor.toPlainText()
    assert result == formatted(source, mode)
    assert result != source
    editor.undo()
    assert editor.toPlainText() == source
    editor.redo()
    assert editor.toPlainText() == result
    editor.document().setModified(False)
    window.run_auto_indent()
    assert not editor.document().isModified()
    editor.undo()
    assert editor.toPlainText() == source


def test_gui_selection_context_and_error_location_are_utf16_safe(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    editor = window.editor
    source = '<div>\n<span>😀</span>\n<section>\n<div></div>\n</section>\n</div>'
    editor.setPlainText(source)
    window._set_edit_mode(EditMode.HTML)
    start, end = source.index('<section>'), source.index('</section>') + len('</section>')
    cursor = editor.textCursor()
    cursor.setPosition(editor.text_position_to_cursor_position(start))
    cursor.setPosition(editor.text_position_to_cursor_position(end), QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)
    window.run_auto_indent()
    assert editor.toPlainText() == formatted(source, EditMode.HTML, 2, (start, end))
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(str(args[2])))
    invalid = '{"x":"😀"}\n{"x":}'
    editor.setPlainText(invalid)
    editor.document().setModified(False)
    window._set_edit_mode(EditMode.JSONL)
    window.run_auto_indent()
    assert editor.toPlainText() == invalid and not editor.document().isModified()
    assert len(warnings) == 1 and '2' in warnings[0]
    assert editor.textCursor().blockNumber() == 1


def test_settings_persist_restore_and_separate_tab_display_width(window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = EditorSettings(tab_width=8, auto_indent_width=4, auto_indent_enabled=False)
    dialog = OptionsDialog(Translator(Path('resources'), 'ja'), settings)
    assert dialog.values().tab_width == 8
    assert dialog.values().auto_indent_width == 4
    assert not dialog.values().auto_indent_enabled
    dialog.restore_defaults_button.click()
    assert dialog.values().auto_indent_width == 2
    assert dialog.values().auto_indent_enabled
    manager = SettingsManager(tmp_path / 'settings-test.json')
    manager.save(**asdict(settings))
    assert manager.load().auto_indent_width == 4
    manager.settings_path.write_text('{"auto_indent_width":999,"auto_indent_enabled":false}', encoding='utf-8')
    assert manager.load().auto_indent_width == 2

    def accept(options: OptionsDialog) -> int:
        options.auto_indent_width_spin.setValue(4)
        options.auto_indent_checkbox.setChecked(False)
        return OptionsDialog.DialogCode.Accepted

    monkeypatch.setattr(OptionsDialog, 'exec', accept)
    window.show_options_dialog()
    assert not window.auto_indent_action.isEnabled()
    restored = MainWindow(settings_path=window.settings_manager.settings_path, restore_unsaved_backup=False)
    assert restored.auto_indent_width == 4 and not restored.auto_indent_enabled
    before = restored.editor.toPlainText()
    restored.run_auto_indent()
    assert restored.editor.toPlainText() == before


def test_unsupported_and_limits() -> None:
    with pytest.raises(IndentError, match='unsupported'):
        formatted('plain', EditMode.TEXT)
    with pytest.raises(IndentError, match='limit'):
        formatted('<div>' * 101, EditMode.HTML)
    with pytest.raises(IndentError, match='limit'):
        formatted(' ' * 1_000_001, EditMode.JSON)
