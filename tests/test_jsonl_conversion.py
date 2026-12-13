"""Expanded JSON records can return to JSONL without flattening or data loss."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from dialogs.jsonl_conversion_dialog import JsonlConversionDialog
from editor.auto_indent import IndentError
from editor.edit_mode import EditMode
from editor.json_structure import format_json, parse_json_structure
from editor.jsonl_conversion import convert_to_jsonl
from main import MainWindow


@pytest.fixture
def window(tmp_path: Path) -> MainWindow:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    return MainWindow(settings_path=tmp_path / 'settings.json', restore_unsaved_backup=False)


@pytest.mark.parametrize(('source', 'expected', 'count'), [
    ('{\n "key": {\n "child": {"value": 1}\n }\n}', '{ "key": { "child": { "value": 1 } } }', 1),
    ('{\n "a": 1\n}\n\n{\n "b": 2\n}\n', '{ "a": 1 }\n{ "b": 2 }\n', 2),
    ('[\n {"id":1},\n {"id":2}\n]', '[ { "id": 1 }, { "id": 2 } ]', 1),
    ('42\ntrue\nnull\n"text"', '42\ntrue\nnull\n"text"', 4),
    ('{\n "brace": "} { [ ]", "n": 1e400, "k\\u0065y": "a\\nb"\n}',
     '{ "brace": "} { [ ]", "n": 1e400, "k\\u0065y": "a\\nb" }', 1),
])
def test_complete_values_are_preserved_as_distinct_records(source: str, expected: str, count: int) -> None:
    result = convert_to_jsonl(source)
    assert result.text == expected and result.record_count == count
    lines = result.text.split('\n')
    assert len([line for line in lines if line]) == count
    for line in lines:
        if line:
            json.loads(line, parse_int=str, parse_float=str)
    assert convert_to_jsonl(result.text) == result


def test_expanded_jsonl_roundtrip_preserves_records_arrays_escapes_and_numbers() -> None:
    records = ['{"x":{"n":1e400,"emoji":"😀","s":"\\u65e5\\n"}}', '[1,{"id":2}]']
    expanded = '\r\n\r\n'.join(format_json(record, parse_json_structure(record).root).replace('\n', '\r\n')
                                 for record in records) + '\r\n'
    result = convert_to_jsonl(expanded)
    assert result.record_count == 2 and result.text.count('\r\n') == 2
    assert '\\u65e5\\n' in result.text and '1e400' in result.text
    assert [json.loads(line, parse_int=str, parse_float=str) for line in result.text.split('\r\n') if line] == [
        json.loads(record, parse_int=str, parse_float=str) for record in records
    ]


@pytest.mark.parametrize('source', ['', ' \n ', '{"x":1}\n{"x":}', '{}{}', '01',
                                   '{"x":1,"x":2}', '{}\nNaN', '{}\nInfinity', '{}\ngarbage'])
def test_invalid_inputs_are_rejected_before_any_result(source: str) -> None:
    with pytest.raises(IndentError):
        convert_to_jsonl(source)


@pytest.mark.parametrize('source', ['x' * 1_000_001, '[' * 101 + '0' + ']' * 101, '{}\n' * 20_001],
                         ids=['size', 'depth', 'record-count'])
def test_conversion_limits_are_enforced(source: str) -> None:
    with pytest.raises(IndentError, match='limit'):
        convert_to_jsonl(source)


def test_error_position_refers_to_original_multiline_source() -> None:
    source = '{\n"emoji": "😀"\n}\n\n{\n"bad":\n}'
    with pytest.raises(IndentError) as caught:
        convert_to_jsonl(source)
    assert source[caught.value.position] == '}'
    assert source.count('\n', 0, caught.value.position) == 6


def test_cancel_preserves_source_selection_dirty_state_and_mode(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    source = '{\n"key": {"child": 1}\n}'
    window.editor.setPlainText(source)
    window.editor.document().setModified(False)
    window._set_edit_mode(EditMode.JSON)
    cursor = window.editor.textCursor()
    cursor.setPosition(2)
    cursor.setPosition(7, QTextCursor.MoveMode.KeepAnchor)
    window.editor.setTextCursor(cursor)
    selection = cursor.selectedText()

    def reject(dialog: JsonlConversionDialog) -> QDialog.DialogCode:
        assert dialog.conversion.record_count == 1
        assert dialog.preview.toPlainText() == '{ "key": { "child": 1 } }'
        assert window.editor.toPlainText() == source
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(JsonlConversionDialog, 'exec', reject)
    window.run_jsonl_conversion()
    assert window.editor.toPlainText() == source and not window.editor.document().isModified()
    assert not window.editor.document().isUndoAvailable()
    assert window.editor.textCursor().selectedText() == selection
    assert window._active_edit_mode() is EditMode.JSON


def test_apply_one_undo_save_as_jsonl_and_reload(
    window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = '{\n"key": {"child": 1}\n}\n\n{\n"next": 2\n}\n'
    original_path, output_path = tmp_path / 'input.json', tmp_path / 'output.jsonl'
    original_path.write_text(source, encoding='utf-8')
    window.editor.setPlainText(source)
    window._set_current_file_state(original_path)
    window._set_edit_mode(EditMode.JSON)
    monkeypatch.setattr(JsonlConversionDialog, 'exec', lambda dialog: QDialog.DialogCode.Accepted)
    window.jsonl_convert_action.trigger()
    expected = convert_to_jsonl(source).text
    assert window.editor.toPlainText() == expected
    assert window._active_edit_mode() is EditMode.JSONL
    assert original_path.read_text(encoding='utf-8') == source

    def save_dialog(dialog: QFileDialog) -> QFileDialog.DialogCode:
        assert dialog.defaultSuffix() == 'jsonl'
        assert Path(dialog.selectedFiles()[0]).name == 'input.jsonl'
        assert any('*.ndjson' in name for name in dialog.nameFilters())
        dialog.selectFile(str(output_path))
        return QFileDialog.DialogCode.Accepted

    monkeypatch.setattr(QFileDialog, 'exec', save_dialog)
    window.newline_code = 'lf'
    assert window.save_file_as()
    assert original_path.read_text(encoding='utf-8') == source
    assert output_path.read_text(encoding='utf-8') == expected
    with output_path.open(encoding='utf-8') as stream:
        assert len([json.loads(line) for line in stream]) == 2
    window.editor.undo()
    assert window.editor.toPlainText() == source
    window.editor.redo()
    assert window.editor.toPlainText() == expected
    window.editor.document().setModified(False)


@pytest.mark.parametrize('change', ['edit', 'tab', 'readonly'])
def test_stale_confirmation_is_refused(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    source = '{\n"key": 1\n}'
    window.editor.setPlainText(source)
    window._set_edit_mode(EditMode.JSON)
    origin = window.editor
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(str(args[2])))

    def stale(dialog: JsonlConversionDialog) -> QDialog.DialogCode:
        if change == 'edit':
            origin.insertPlainText('changed')
        elif change == 'tab':
            window._create_editor_tab('another tab')
        else:
            origin.setReadOnly(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(JsonlConversionDialog, 'exec', stale)
    window.run_jsonl_conversion()
    assert warnings
    assert origin.toPlainText() != '{ "key": 1 }'
    origin.document().setModified(False)


def test_invalid_record_never_changes_editor(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    source = '{\n"key": 1\n}\n{\n"broken":\n}'
    window.editor.setPlainText(source)
    window.editor.document().setModified(False)
    window._set_edit_mode(EditMode.JSONL)
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(str(args[2])))
    window.run_jsonl_conversion()
    assert warnings
    assert window.editor.toPlainText() == source and not window.editor.document().isModified()
    assert not window.editor.document().isUndoAvailable()


def test_readonly_and_noop_conversion_do_not_create_undo(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    source = '{ "key": 1 }\n'
    window.editor.setPlainText(source)
    window.editor.document().setModified(False)
    window._set_edit_mode(EditMode.JSON)
    calls: list[JsonlConversionDialog] = []
    monkeypatch.setattr(JsonlConversionDialog, 'exec', lambda dialog: calls.append(dialog) or QDialog.DialogCode.Accepted)
    window.editor.setReadOnly(True)
    window.run_jsonl_conversion()
    assert not calls
    window.editor.setReadOnly(False)
    window.run_jsonl_conversion()
    assert calls
    assert not window.editor.document().isUndoAvailable()
    assert not window.editor.document().isModified()
    assert window._active_edit_mode() is EditMode.JSONL


def test_new_jsonl_document_save_filter_is_jsonl(window: MainWindow) -> None:
    window._set_edit_mode(EditMode.JSONL)
    dialog = QFileDialog(window)
    window._configure_save_file_types(dialog)
    assert dialog.defaultSuffix() == 'jsonl'
    assert window.options_menu.actions()[-1] is window.auto_indent_action
