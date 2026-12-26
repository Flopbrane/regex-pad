"""Width units share geometry and survive settings / options round trips."""
from pathlib import Path

import pytest
from PySide6.QtGui import QFont, QFontMetricsF
from PySide6.QtWidgets import QApplication

from dialogs.options_dialog import OptionsDialog
from editor.text_editor import TextEditor
from localization.translator import Translator
from main import MainWindow
from settings.settings_manager import EditorSettings, SettingsManager


@pytest.mark.parametrize("mode,reference", [("half", "0"), ("full", "あ"), ("pixel", None)])
@pytest.mark.parametrize("size", [10, 13, 16, 20])
def test_width_units_match_layout_without_text_changes(mode: str, reference: str | None, size: int) -> None:
    app = QApplication.instance() or QApplication([])
    editor = TextEditor()
    editor.resize(1500, 400)
    editor.setFont(QFont("Yu Gothic UI", size))
    editor.setPlainText((reference or "0") * 80)
    editor.document().setModified(False)
    source = editor.toPlainText()
    editor.set_fixed_column_wrap_options(enabled=True, column=80 if mode == "pixel" else 8, width_mode=mode)
    editor.show()
    app.processEvents()
    unit = 1.0 if reference is None else QFontMetricsF(editor.document().defaultFont(), editor.viewport()).horizontalAdvance(reference)
    assert editor.reference_character_width() == pytest.approx(unit)
    line = editor.document().firstBlock().layout().lineAt(0)
    assert abs(line.width() - editor.fixed_column_wrap_pixel_width()) < 1.1
    if reference is not None:
        assert line.textLength() == 8
    guide = editor.fixed_column_wrap_line_x()
    assert guide is not None
    assert abs(guide - (editor.text_origin_x() + line.width())) < 1.1
    assert editor.toPlainText() == source
    assert not editor.document().isModified()


@pytest.mark.parametrize("mode", ["half", "full", "pixel"])
def test_options_and_window_save_restore_units(tmp_path: Path, mode: str) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    settings_path = tmp_path / "settings.json"
    dialog = OptionsDialog(Translator(Path("resources"), "en"), EditorSettings(ruler_width_mode=mode))
    assert dialog.values().ruler_width_mode == mode
    window = MainWindow(settings_path=settings_path, restore_unsaved_backup=False)
    window.ruler_width_mode = dialog.values().ruler_width_mode
    window.fixed_column_wrap_enabled = True
    window.fixed_column_wrap_column = 1200 if mode == "pixel" else 8
    window._apply_fixed_column_wrap_options_to_all_tabs()
    window._save_settings()
    assert SettingsManager(settings_path).load().ruler_width_mode == mode
    restored = MainWindow(settings_path=settings_path, restore_unsaved_backup=False)
    assert restored.editor.ruler_width_mode == mode
    assert restored.editor.fixed_column_wrap_column == window.fixed_column_wrap_column
    restored.new_file()
    assert restored.editor.ruler_width_mode == mode


@pytest.mark.parametrize("data", ['{}', '{"ruler_width_mode":"unknown"}', '{"ruler_width_mode":[]}'])
def test_old_or_invalid_units_use_half_width(tmp_path: Path, data: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(data, encoding="utf-8")
    assert SettingsManager(path).load().ruler_width_mode == "half"
