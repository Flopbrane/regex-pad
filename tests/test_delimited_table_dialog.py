"""Exercise preview, cancellation, target validation, and single-step undo."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QDialog

from dialogs.delimited_table_dialog import DelimitedTableDialog
from localization.translator import Translator
from main import MainWindow


@pytest.fixture(scope='session')
def app() -> QApplication:
    application = QApplication.instance() or QApplication(sys.argv)
    assert isinstance(application, QApplication)
    return application


def test_preview_invalidates_previous_result_and_blocks_accept(app: QApplication) -> None:
    _ = app
    translator = Translator(Path(__file__).parents[1] / 'resources', 'ja')
    dialog = DelimitedTableDialog('ID,title\n101,朝', translator)
    assert dialog.apply_button.isEnabled()
    assert '| 101 | 朝 |' in dialog.markdown_text
    dialog.format_combo.setCurrentIndex(dialog.format_combo.findData('tsv'))
    assert not dialog.apply_button.isEnabled()
    assert dialog.markdown_text == ''
    assert dialog.markdown_preview.toPlainText() == ''
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_preview_merge_and_generated_headers(app: QApplication) -> None:
    _ = app
    translator = Translator(Path(__file__).parents[1] / 'resources', 'ja')
    dialog = DelimitedTableDialog('ID title date\n101 朝 2026-11-01 07:00:00', translator)
    assert not dialog.apply_button.isEnabled()
    dialog.merge_check.setChecked(True)
    assert dialog.apply_button.isEnabled()
    assert '2026-11-01 07:00:00' in dialog.markdown_text
    dialog.header_check.setChecked(False)
    assert dialog.markdown_text.startswith('| 列1 | 列2 | 列3 |')
    assert '| ID | title | date |' in dialog.markdown_text


def _selected_window() -> tuple[MainWindow, str]:
    window = MainWindow()
    source = '😀前\na,b\n1,2\n後😀'
    window.editor.setPlainText(source)
    cursor = window.editor.textCursor()
    cursor.setPosition(window.editor.text_position_to_cursor_position(source.index('a,b')))
    cursor.setPosition(
        window.editor.text_position_to_cursor_position(source.index('\n後')),
        QTextCursor.MoveMode.KeepAnchor,
    )
    window.editor.setTextCursor(cursor)
    return window, source


def test_apply_only_selection_with_unicode_and_one_step_undo(
    app: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = app
    window, source = _selected_window()
    monkeypatch.setattr(DelimitedTableDialog, 'exec', lambda self: QDialog.DialogCode.Accepted)
    window.convert_selected_delimited_data_to_markdown()
    converted = '😀前\n| a | b |\n| --- | --- |\n| 1 | 2 |\n後😀'
    assert window.editor.toPlainText() == converted
    window.editor.undo()
    assert window.editor.toPlainText() == source
    window.editor.redo()
    assert window.editor.toPlainText() == converted


def test_cancel_preserves_source_selection_dirty_and_undo(
    app: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = app
    window, source = _selected_window()
    cursor = window.editor.textCursor()
    document = window.editor.document()
    before = (cursor.anchor(), cursor.position(), document.isModified(), document.isUndoAvailable())
    monkeypatch.setattr(DelimitedTableDialog, 'exec', lambda self: QDialog.DialogCode.Rejected)
    window.convert_selected_delimited_data_to_markdown()
    cursor = window.editor.textCursor()
    assert window.editor.toPlainText() == source
    assert (cursor.anchor(), cursor.position(), document.isModified(), document.isUndoAvailable()) == before


def test_stale_document_is_not_overwritten(app: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    _ = app
    window, _ = _selected_window()

    def mutate(dialog: DelimitedTableDialog) -> int:
        assert dialog.markdown_text
        window.editor.setPlainText('changed while open')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(DelimitedTableDialog, 'exec', mutate)
    window.convert_selected_delimited_data_to_markdown()
    assert window.editor.toPlainText() == 'changed while open'
    assert window.statusBar().currentMessage() == window.translator.text('delimited_table.stale')


def test_no_selection_does_not_open_dialog(app: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    _ = app
    window = MainWindow()

    def unexpected(dialog: DelimitedTableDialog) -> int:
        raise AssertionError('Dialog should not be opened')

    monkeypatch.setattr(DelimitedTableDialog, 'exec', unexpected)
    window.convert_selected_delimited_data_to_markdown()
    assert window.statusBar().currentMessage() == window.translator.text('status.select_text')


def test_table_transform_action_produces_styled_custom_html(app: QApplication) -> None:
    _ = app
    window = MainWindow()
    window.editor.setPlainText('| ID | title |\n| --- | --- |\n| 101 | 朝 |')
    window.editor.selectAll()
    window.wordpress_table_transform_action.trigger()
    result = window.editor.toPlainText()
    assert result.startswith('<!-- wp:html -->')
    assert result.endswith('<!-- /wp:html -->')
    assert '<!-- wp:table' not in result
    assert 'border-collapse:collapse' in result
    assert 'padding:5px 10px;vertical-align:middle;text-align:left;' in result
    assert '>101</td>' in result


def test_csv_to_markdown_to_custom_html_roundtrip(app: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    _ = app
    window = MainWindow()
    window.editor.setPlainText('ID,title,date\n101,"朝, のケア",2026-11-01 07:00:00')
    window.editor.selectAll()
    monkeypatch.setattr(DelimitedTableDialog, 'exec', lambda self: QDialog.DialogCode.Accepted)
    window.delimited_table_action.trigger()
    assert '| 101 | 朝, のケア | 2026-11-01 07:00:00 |' in window.editor.toPlainText()
    window.editor.selectAll()
    window.wordpress_table_transform_action.trigger()
    result = window.editor.toPlainText()
    assert '<!-- wp:html -->' in result and '<!-- wp:table' not in result
    assert '朝, のケア' in result and '2026-11-01 07:00:00' in result
