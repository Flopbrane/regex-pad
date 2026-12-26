"""Frame generation and the separate editor dialog's apply boundary."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit

from dialogs.frame_design_dialog import FrameDesignDialog
from editor.edit_mode import EditMode
from editor.frame_designer import (
    FrameDesign,
    FrameError,
    frame_preset,
    frame_target,
    valid_field,
)
from localization.translator import Translator
from main import MainWindow
from marker_style_spec import parse_marker


@pytest.fixture
def app() -> QApplication:
    application = QApplication.instance() or QApplication([])
    assert isinstance(application, QApplication)
    return application


def test_border_color_override_preserves_individual_width_and_style() -> None:
    design = frame_preset().update_borders(1, width=7, style="double")
    design = design.update_borders(None, color="#123456")
    assert (design.borders[1].width, design.borders[1].style) == (7, "double")
    assert design.borders[0].width == 1
    assert all(border.color == "#123456" for border in design.borders)
    assert design.css()[1].index("border:") < design.css()[1].index("border-right:")
    assert FrameDesign.from_json(design.to_json()) == design


def test_property_validation_and_corrupt_presets() -> None:
    assert valid_field("margin", "-1em auto 0 5%")
    assert valid_field("border-radius", "0 2px 3rem 4%")
    assert not valid_field("padding", "-1px")
    assert not valid_field("background-color", "red; background: url(https://example.invalid)")
    for value in ("{", "[]", '{"schema_version":true}', '{"schema_version":2}'):
        with pytest.raises(FrameError, match="preset"):
            FrameDesign.from_json(value)


def test_wp_html_retains_selected_markup_and_does_not_nest_comments() -> None:
    body = '<p id="keep">日本語 <em>markup</em></p>'
    design = frame_preset()
    fresh = frame_target(body, 0, len(body), EditMode.WORDPRESS).render(design)
    assert fresh.startswith("<!-- wp:html -->\n<div ")
    assert fresh.count("<!-- wp:html -->") == 1
    assert body in fresh
    source = "<!-- wp:html -->\n" + body + "\n<!-- /wp:html -->"
    start = source.index(body)
    inside = frame_target(source, start, start + len(body), EditMode.WORDPRESS).render(design)
    assert "<!-- wp:" not in inside and body in inside
    for invalid, start, end in (
        (source, 0, len(source)),
        ("<div>a</div><div>b</div>", 5, 18),
        ('<p id="x">text</p>', 4, 4),
        ("<!-- wp:paragraph --><p>text</p><!-- /wp:paragraph -->", 23, 23),
        ("plain text", 4, 4),
    ):
        with pytest.raises(FrameError, match="boundary"):
            frame_target(invalid, start, end, EditMode.WORDPRESS)
    insert = frame_target("next block", 0, 0, EditMode.WORDPRESS).render(design)
    assert insert.endswith("<!-- /wp:html -->\n")


def test_markdown_uses_existing_role_syntax_and_preserves_body() -> None:
    body = "日本語 **太字**\n次の行\n"
    target = frame_target(body, 0, len(body), EditMode.MARKDOWN)
    result = target.render(frame_preset("accent", markdown=True), "INFO")
    opening = result.split("\n", 1)[0]
    parsed = parse_marker(opening)
    assert parsed is not None
    assert parsed[0] == "INFO"
    assert parsed[1]["border-left-width"] == "5px"
    assert result == opening + "\n" + body + "@@@END\n"
    with pytest.raises(FrameError, match="markdown_style"):
        target.render(frame_preset("lines", markdown=True))
    for source in ("@@@INFO\n本文", "```text\n本文", ":::html\n本文"):
        with pytest.raises(FrameError, match="boundary"):
            frame_target(source, source.index("本文"), len(source), EditMode.MARKDOWN)


def test_dialog_updates_code_and_preview_through_edge_controls(app: QApplication) -> None:
    dialog = FrameDesignDialog("body", 0, 4, EditMode.HTML, Translator(Path("resources"), "en"))
    _, _, shared_color = dialog.border_controls[0]
    right_width, right_style, _ = dialog.border_controls[2]
    right_width.setValue(7)
    right_style.setCurrentText("double")
    shared_color.setText("#123456")
    assert "border-right: 7px double #123456;" in dialog.outputs["CSS"].toPlainText()
    assert "#123456" in dialog.outputs["WP_HTML"].toPlainText()
    dialog.sample.setPlainText("preview only <img src=x>")
    assert "preview only <img src=x>" in dialog.preview.toPlainText()
    assert dialog.replacement is not None and "preview only" not in dialog.replacement
    shared_color.setText("#1")
    assert not dialog.apply_button.isEnabled()
    assert dialog.replacement is None


def test_dialog_preview_reflects_frame_width_and_height(app: QApplication) -> None:
    dialog = FrameDesignDialog("body", 0, 4, EditMode.HTML, Translator(Path("resources"), "en"))
    dialog.show()
    app.processEvents()

    def rendered_size() -> tuple[float, float]:
        table = dialog.preview.document().find("body").currentTable()
        assert table is not None
        rect = dialog.preview.document().documentLayout().frameBoundingRect(table)
        return rect.width(), rect.height()

    for name in ("width", "height", "font-size"):
        assert isinstance(dialog.fields[name], QLineEdit)

    def set_field(name: str, value: str) -> None:
        field = dialog.fields[name]
        assert isinstance(field, QLineEdit)
        field.setText(value)

    set_field("width", "120px")
    set_field("height", "70px")
    app.processEvents()
    assert rendered_size() == pytest.approx((120, 70))
    set_field("width", "300px")
    set_field("height", "180px")
    app.processEvents()
    assert rendered_size() == pytest.approx((300, 180))
    assert "width: 300px" in dialog.outputs["CSS"].toPlainText()
    assert "height: 180px" in dialog.outputs["HTML"].toPlainText()
    dialog.preview_width.setCurrentIndex(1)  # 320 px viewport
    set_field("width", "900px")
    app.processEvents()
    assert rendered_size()[0] == pytest.approx(dialog.preview.viewport().width())
    set_field("width", "50%")
    app.processEvents()
    assert rendered_size()[0] == pytest.approx(dialog.preview.viewport().width() / 2)
    dialog.preview_width.setCurrentIndex(0)
    # Allow the queued resize refresh to release the previous 320 px cap.
    dialog.resize(1300, 680)
    QTest.qWait(20)
    set_field("font-size", "32px")
    set_field("width", "10em")
    app.processEvents()
    assert rendered_size()[0] == pytest.approx(320)
    set_field("width", "50%")
    dialog.resize(1300, 680)
    for _ in range(3):
        app.processEvents()
    assert rendered_size()[0] == pytest.approx(dialog.preview.viewport().width() / 2, abs=1)
    dialog.close()


def test_existing_frame_border_edit_does_not_repeat_preview_refresh(
    app: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = '<div style="border: 1px solid #999999;">' + 'x' * 2000 + '</div>'
    point = source.index('xxx')
    dialog = FrameDesignDialog(source, point, point, EditMode.HTML, Translator(Path("resources"), "en"))
    assert dialog.existing is not None
    calls = 0
    original_refresh = dialog._refresh

    def count_refresh() -> None:
        nonlocal calls
        calls += 1
        original_refresh()

    monkeypatch.setattr(dialog, "_refresh", count_refresh)
    dialog.show()
    app.processEvents()
    width = dialog.border_controls[0][0]
    QTest.mouseClick(width, Qt.MouseButton.LeftButton)
    width.setValue(2)
    QTest.qWait(350)
    assert calls < 15
    assert dialog.apply_button.isEnabled()
    assert 'border' in dialog.outputs['CSS'].toPlainText()
    assert '2px' in dialog.outputs['CSS'].toPlainText()
    dialog.close()


@pytest.mark.parametrize("action", ["apply", "cancel", "stale", "edited"])
def test_editor_action_applies_in_one_undo_only_to_original_selection(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json", restore_unsaved_backup=False)
    window._set_edit_mode(EditMode.MARKDOWN)
    source = "🙂 **本文**"
    window.editor.setPlainText(source)
    window.editor.selectAll()

    def run(dialog: FrameDesignDialog) -> QDialog.DialogCode:
        assert dialog.apply_button.isEnabled()
        if action == "stale":
            cursor = window.editor.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            window.editor.setTextCursor(cursor)
        if action == "edited":
            window.editor.setPlainText("edited after opening")
        return QDialog.DialogCode.Rejected if action == "cancel" else QDialog.DialogCode.Accepted

    monkeypatch.setattr(FrameDesignDialog, "exec", run)
    window.frame_designer_action.trigger()
    if action == "apply":
        assert window.editor.toPlainText().startswith("@@@BOX(")
        assert source in window.editor.toPlainText()
        result = window.editor.toPlainText()
        window.editor.undo()
        assert window.editor.toPlainText() == source
        window.editor.redo()
        assert window.editor.toPlainText() == result
        window.editor.undo()
    assert window.editor.toPlainText() == ("edited after opening" if action == "edited" else source)


def test_frame_diagnostics_record_stages_without_document_text(
    app: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dialogs import frame_design_dialog as module

    records: list[tuple[str, dict[str, object]]] = []

    class LoggerStub:
        def info(self, message: str, **kwargs: object) -> None:
            records.append((message, kwargs))

    monkeypatch.setattr(module, "get_logger", lambda: LoggerStub())
    secret = "本文をログに書かない秘密の文字列"
    dialog = FrameDesignDialog(secret, 0, len(secret), EditMode.HTML, Translator(Path("resources"), "en"))
    dialog.show()
    app.processEvents()
    width = dialog.border_controls[0][0]
    QTest.mouseClick(width.lineEdit(), Qt.MouseButton.LeftButton)
    width.setValue(2)
    assert any(record[1].get("action") == "frame_designer.width_click" for record in records)
    assert any(record[1].get("action") == "frame_designer.preview_html" and record[1].get("status") == "started" for record in records)
    assert any(record[1].get("action") == "frame_designer.refresh" and record[1].get("status") == "completed" for record in records)
    assert secret not in repr(records)

    def fail(_value: str) -> None:
        raise RuntimeError(secret)

    monkeypatch.setattr(dialog.preview, "setHtml", fail)
    with pytest.raises(RuntimeError):
        dialog._refresh_with_diagnostics("test_failure")
    assert any(record[1].get("status") == "failed" and isinstance(context := record[1].get("context"), dict)
               and context.get("error_type") == "RuntimeError" for record in records)
    assert secret not in repr(records)
    dialog.close()
