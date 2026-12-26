"""Marker repair is explicit, preserves colors, and never discards stale data silently."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from dialogs.marker_repair_dialog import MarkerRepairDialog
from editor.text_editor import TextEditor


def make_dialog(tmp_path: Path) -> tuple[MarkerRepairDialog, Path, TextEditor]:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / '台本.md'
    path.write_text('古い台詞\n削除された台詞', encoding='utf-8')
    original = TextEditor()
    original.setPlainText(path.read_text(encoding='utf-8'))
    original.script_markers.load(path)
    original.script_markers.add(0, 4, 'yellow')
    original.script_markers.add(5, 12, 'blue')
    original.script_markers.save(path)
    path.write_text('前置き😀\n新しい台詞です', encoding='utf-8')
    editor = TextEditor()
    editor.setPlainText(path.read_text(encoding='utf-8'))
    editor.document().setModified(False)
    assert editor.script_markers.load(path) is not None
    return MarkerRepairDialog(editor, path, lambda key: key), path, editor


def test_repair_reassigns_color_and_deletes_only_explicit_item(tmp_path: Path) -> None:
    dialog, path, editor = make_dialog(tmp_path)
    sidecar = editor.script_markers.sidecar(path)
    before = sidecar.read_bytes()
    assert '古い台詞' in dialog.list.item(0).text()
    assert '削除された台詞' in dialog.list.item(1).text()
    dialog.accept()
    assert sidecar.read_bytes() == before
    cursor = QTextCursor(dialog.source.document())
    cursor.setPosition(6)
    cursor.setPosition(11, QTextCursor.MoveMode.KeepAnchor)
    dialog.source.setTextCursor(cursor)
    dialog._assign()
    assert '新しい台詞' in dialog.list.item(0).text()
    dialog.list.setCurrentRow(1)
    dialog._remove()
    assert sidecar.read_bytes() == before
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    data = json.loads(sidecar.read_text(encoding='utf-8'))
    assert [(item['text'], item['color']) for item in data['markers']] == [('新しい台詞', 'yellow')]
    assert editor.script_markers.load(path) is None


def test_cancel_and_sidecar_change_preserve_data(tmp_path: Path, monkeypatch) -> None:
    dialog, path, editor = make_dialog(tmp_path)
    sidecar = editor.script_markers.sidecar(path)
    before = sidecar.read_bytes()
    dialog._remove()
    dialog.reject()
    assert sidecar.read_bytes() == before
    dialog, path, editor = make_dialog(tmp_path)
    sidecar = editor.script_markers.sidecar(path)
    while dialog.items:
        dialog.list.setCurrentRow(0)
        dialog._remove()
    changed = b'{"changed":true}'
    sidecar.write_bytes(changed)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: QMessageBox.StandardButton.Ok)
    dialog.accept()
    assert sidecar.read_bytes() == changed
    assert dialog.result() != QDialog.DialogCode.Accepted


def test_changed_color_and_old_json_without_text(tmp_path: Path) -> None:
    dialog, path, editor = make_dialog(tmp_path)
    sidecar = editor.script_markers.sidecar(path)
    data = json.loads(sidecar.read_text(encoding='utf-8'))
    del data['markers'][0]['text']
    data['markers'].pop()
    sidecar.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    dialog = MarkerRepairDialog(editor, path, lambda key: key)
    assert 'marker_repair.no_text' in dialog.list.item(0).text()
    dialog.color.setCurrentIndex(dialog.color.findData('green'))
    cursor = QTextCursor(dialog.source.document())
    cursor.setPosition(6)
    cursor.setPosition(11, QTextCursor.MoveMode.KeepAnchor)
    dialog.source.setTextCursor(cursor)
    dialog._assign()
    dialog.accept()
    saved = json.loads(sidecar.read_text(encoding='utf-8'))['markers'][0]
    assert saved['color'] == 'green'
    assert saved['text'] == '新しい台詞'


def test_refuses_if_file_changed_before_dialog(tmp_path: Path) -> None:
    import pytest
    _dialog, path, editor = make_dialog(tmp_path)
    path.write_text('other data', encoding='utf-8')
    with pytest.raises(ValueError, match='marker_repair.source_changed'):
        MarkerRepairDialog(editor, path, lambda key: key)


def test_repair_compares_qt_normalized_text_and_still_detects_byte_changes(tmp_path: Path, monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    path = tmp_path / '特殊文字.md'
    raw = 'alpha\u00a0beta\u2028gamma\u2029delta\r\nend'
    path.write_bytes(raw.encode('utf-8'))
    editor = TextEditor()
    editor.setPlainText(raw)
    editor.document().setModified(False)
    editor.script_markers.load(path)
    editor.script_markers.add(0, 5, 'yellow')
    editor.script_markers.save(path)
    dialog = MarkerRepairDialog(editor, path, lambda key: key)
    cursor = QTextCursor(dialog.source.document())
    cursor.setPosition(0)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    dialog.source.setTextCursor(cursor)
    dialog._assign()
    # Text looks identical in Qt, but external byte changes must still block saving.
    path.write_bytes(raw.replace('\u00a0', ' ').encode('utf-8'))
    original_sidecar = editor.script_markers.sidecar(path).read_bytes()
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: QMessageBox.StandardButton.Ok)
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert editor.script_markers.sidecar(path).read_bytes() == original_sidecar
