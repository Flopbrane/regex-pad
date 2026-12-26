"""Rounded preview pixels, valid-unit hints, and unchanged source output."""
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from dialogs.frame_design_dialog import FrameDesignDialog
from dialogs.frame_preview import rounded_path
from editor.edit_mode import EditMode
from editor.frame_designer import DEFAULT_FIELDS
from localization.translator import Translator


def make_dialog(language: str = "en") -> tuple[QApplication, FrameDesignDialog]:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    dialog = FrameDesignDialog("Sample text", 0, 11, EditMode.HTML, Translator(Path("resources"), language))
    dialog.resize(1150, 760)
    for name, value in {"width": "240px", "height": "140px", "background-color": "#DDF5CE"}.items():
        set_field(dialog, name, value)
    dialog.show()
    app.processEvents()
    return app, dialog


def set_field(dialog: FrameDesignDialog, name: str, value: str) -> None:
    field = dialog.fields[name]
    assert isinstance(field, QLineEdit)
    field.setText(value)


@pytest.mark.parametrize("radius", ["0", "35px", "2em", "2rem", "25%"])
def test_radius_changes_actual_preview_pixels_and_keeps_output(radius: str) -> None:
    app, dialog = make_dialog()
    set_field(dialog, "border-radius", radius)
    app.processEvents()
    rect = dialog.preview.frame_rect()
    assert rect is not None
    image = dialog.preview.viewport().grab().toImage()
    dpr = image.devicePixelRatio()

    def color(x: float, y: float) -> QColor:
        return image.pixelColor(round(x * dpr), round(y * dpr))

    assert color(rect.left() + 4, rect.top() + 4) == (
        QColor("#DDF5CE") if radius == "0" else dialog.preview.palette().base().color()
    )
    assert color(rect.center().x(), rect.center().y()) == QColor("#DDF5CE")
    assert f"border-radius: {radius};" in dialog.outputs["CSS"].toPlainText()
    assert f"border-radius: {radius};" in dialog.outputs["HTML"].toPlainText()
    assert dialog.source == "Sample text"
    # Native text stays inside the painted padding, including after scrolling.
    cursor = dialog.preview.document().find("Sample text")
    position = dialog.preview.cursorRect(cursor).topLeft()
    assert position.x() > rect.left() + 10
    assert position.y() > rect.top() + 10


def test_corner_shorthand_and_percentages() -> None:
    _app, dialog = make_dialog()
    rect = QRectF(0, 0, 200, 100)
    for value, expected in (
        ("10px", [(10, 10)] * 4),
        ("10px 20px", [(10, 10), (20, 20), (10, 10), (20, 20)]),
        ("10px 20px 30px", [(10, 10), (20, 20), (30, 30), (20, 20)]),
        ("10px 20px 30px 40px", [(10, 10), (20, 20), (30, 30), (40, 40)]),
        ("25%", [(50, 25)] * 4),
    ):
        set_field(dialog, "border-radius", value)
        assert dialog.preview.corner_radii(rect) == expected
    path = rounded_path(rect, [(500, 500)] * 4)
    assert path.boundingRect() == rect
    assert path.contains(rect.center())
    assert not path.contains(QPointF(1, 1))
    set_field(dialog, "font-size", "0")
    set_field(dialog, "border-radius", "2em")
    assert dialog.preview.corner_radii(rect) == [(0, 0)] * 4


@pytest.mark.parametrize("style", ["none", "solid", "dashed", "dotted", "double"])
def test_border_styles_selection_and_scroll_are_drawable(style: str) -> None:
    app, dialog = make_dialog()
    dialog.border_controls[0][1].setCurrentText(style)
    dialog.border_controls[4][0].setValue(6)
    dialog.sample.setPlainText("Sample text\n" * 100)
    app.processEvents()
    dialog.preview.verticalScrollBar().setValue(40)
    dialog.preview.selectAll()
    image = dialog.preview.viewport().grab()
    assert not image.isNull()
    assert dialog.preview.textCursor().selection().toPlainText().count("Sample text") == 100
    assert dialog.source == "Sample text"
    assert style in dialog.outputs["CSS"].toPlainText()


@pytest.mark.parametrize("language", ["ja", "en"])
def test_all_fields_labels_and_controls_have_localized_hints(language: str) -> None:
    _app, dialog = make_dialog(language)
    labels = {label.text(): label for label in dialog.findChildren(QLabel)}
    for name in DEFAULT_FIELDS:
        hint = dialog.fields[name].toolTip()
        assert hint and "frame_designer.hint" not in hint
        assert labels[name].toolTip() == hint
    for width, style, color in dialog.border_controls:
        assert "px" in width.toolTip()
        assert width.lineEdit().toolTip() == width.toolTip()
        assert "solid" in style.toolTip()
        assert "#RRGGBB" in color.toolTip()
    assert all(button.toolTip() for button in dialog.findChildren(QPushButton))
    for name in ("border-radius", "width", "padding"):
        assert all(unit in dialog.fields[name].toolTip() for unit in ("px", "em", "rem", "%"))
    assert "normal" in dialog.fields["letter-spacing"].toolTip()
    assert "1.8" in dialog.fields["line-height"].toolTip()
    # Inspecting hints and selecting preview text do not change the source.
    dialog.preview.moveCursor(QTextCursor.MoveOperation.Start)
    assert dialog.source == "Sample text"
