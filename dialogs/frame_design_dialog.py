"""A separate window for frame design, preview, and copying generated code."""

from __future__ import annotations

from dataclasses import replace
from html import escape
from pathlib import Path
from time import monotonic
from uuid import uuid4

from PySide6.QtCore import (
    QEvent,
    QObject,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QTextLength, QTextTable
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app_logging import get_logger
from dialogs.frame_preview import LocalFramePreview as _LocalPreview
from dialogs.frame_preview import preview_pixels as _preview_pixels
from editor.edit_mode import EditMode
from editor.existing_frame import ExistingFrame, FrameEdit, find_existing_frame
from editor.frame_designer import (
    BORDER_STYLES,
    DEFAULT_FIELDS,
    FIELD_CHOICES,
    SIDES,
    FrameDesign,
    FrameError,
    FrameTarget,
    frame_preset,
    frame_target,
    valid_field,
    wp_html,
)
from fileio.file_manager import FileManager
from fileio.read_policy import FileReadRejected
from localization.translator import Translator
from marker_style_spec import schema


class FrameDesignDialog(QDialog):
    def __init__(
        self, source: str, start: int, end: int, mode: EditMode,
        translator: Translator, parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._diagnostic_id = uuid4().hex[:12]
        self._diagnostic_last: dict[str, float] = {}
        self._diagnostic_active = False
        self._diagnostic_resize_count = 0
        self._diagnostic_controls: dict[QObject, str] = {}
        self._diagnostic("open", status="started", existing_frame=None)
        self.mode = mode
        self.source = source
        self.body = source[start:end]
        self.text = translator.text
        self.design = frame_preset(markdown=mode == EditMode.MARKDOWN)
        self.target: FrameTarget | None = None
        self.existing: ExistingFrame | None = None
        self.target_error = ""
        try:
            self.existing = find_existing_frame(source, start, end, mode)
            if self.existing is not None:
                self.design = self.existing.design
                self.body = self.existing.body
            else:
                self.target = frame_target(source, start, end, mode)
        except FrameError as error:
            self.target_error = str(error)
        self.replacement: str | None = None
        self.existing_edits: tuple[FrameEdit, ...] = ()
        self.fields: dict[str, QComboBox | QLineEdit] = {}
        self.border_controls: list[tuple[QDoubleSpinBox, QComboBox, QLineEdit]] = []
        self.border_sliders: list[QSlider] = []
        self.color_buttons: dict[QLineEdit, QPushButton] = {}
        self.setWindowTitle(self.text(
            "frame_designer.edit_title" if self.existing is not None else "frame_designer.title"
        ))
        self.resize(990, 680)

        layout = QVBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        layout.addWidget(splitter, 1)
        settings, review = QWidget(), QWidget()
        splitter.addWidget(settings)
        splitter.addWidget(review)
        splitter.setSizes([445, 545])
        controls = QVBoxLayout(settings)
        self.presets = QComboBox()
        self.presets.setToolTip(self.text("frame_designer.hint.presets"))
        for preset in ("standard", "accent", "lines", "heading"):
            self.presets.addItem(self.text("frame_designer." + preset), preset)
        preset_row = QHBoxLayout()
        preset_row.addWidget(self.presets, 1)
        for label, save in (("import", False), ("export", True)):
            button = QPushButton(self.text("frame_designer." + label))
            button.setToolTip(self.text("frame_designer.hint." + label))
            button.clicked.connect(lambda _checked=False, save=save: self._preset_file(save))
            preset_row.addWidget(button)
        controls.addLayout(preset_row)
        self.sections = QTabWidget()
        controls.addWidget(self.sections, 1)
        border_form = self._form("border")
        for side in (None, *range(4)):
            self._add_border(border_form, side)
        self.mixed = QLabel()
        self.mixed.setWordWrap(True)
        border_form.addRow(self.mixed)
        reset_edges = QPushButton(self.text("frame_designer.reset_edges"))
        reset_edges.setToolTip(self.text("frame_designer.hint.reset_edges"))
        reset_edges.clicked.connect(self._reset_edges)
        border_form.addRow(reset_edges)
        layout_form = self._form("layout")
        self.alignment = QComboBox()
        self.alignment.setToolTip(self.text("frame_designer.hint.alignment"))
        for side in ("left", "center", "right"):
            self.alignment.addItem(self.text("frame_designer." + side), side)
        if self.existing is not None and self.existing.outer is None:
            self.alignment.setEnabled(False)
            self.alignment.setToolTip(self.text("frame_designer.existing_alignment"))
        self._hint_row(layout_form, self.text("frame_designer.alignment"), self.alignment, self.alignment.toolTip())
        self.marker_role = QComboBox()
        self.marker_role.setToolTip(self.text("frame_designer.hint.marker"))
        if mode == EditMode.MARKDOWN:
            for role in ("BOX", *(key for key in schema()["roles"] if key != "BOX")):
                self.marker_role.addItem(f"@@@{role}", role)
            if self.existing is not None:
                self.marker_role.setCurrentIndex(self.marker_role.findData(self.existing.role))
                self.marker_role.setEnabled(False)
            self._hint_row(layout_form, self.text("frame_designer.marker"), self.marker_role, self.marker_role.toolTip())
        typography = self._form("typography")
        for name in DEFAULT_FIELDS:
            form = typography if name.startswith(("font-", "text-", "line-", "letter-")) else layout_form
            if name in FIELD_CHOICES:
                widget = QComboBox()
                for value in FIELD_CHOICES[name]:
                    widget.addItem(value or self.text("frame_designer.unset"), value)
                widget.currentIndexChanged.connect(self._refresh)
            else:
                widget = QLineEdit()
                widget.textChanged.connect(self._refresh)
            hint = self._field_hint(name)
            widget.setToolTip(hint)
            widget.setAccessibleDescription(hint)
            control = self._color_control(widget) if isinstance(widget, QLineEdit) and name.endswith("color") else widget
            self._hint_row(form, name, control, hint)
            self.fields[name] = widget

        output_layout = QVBoxLayout(review)
        preview_top = QHBoxLayout()
        preview_top.addWidget(QLabel(self.text("frame_designer.preview")), 1)
        self.preview_width = QComboBox()
        self.preview_width.setToolTip(self.text("frame_designer.hint.preview_width"))
        self.preview_width.addItem(self.text("frame_designer.full_width"), 0)
        for width in (320, 480, 720, 960):
            self.preview_width.addItem(f"{width} px", width)
        preview_top.addWidget(self.preview_width)
        output_layout.addLayout(preview_top)
        self.sample = QPlainTextEdit(self.body or self.text("frame_designer.sample"))
        self.sample.setToolTip(self.text("frame_designer.hint.sample"))
        self.sample.setAccessibleName(self.text("frame_designer.sample_label"))
        self.sample.setMaximumHeight(75)
        output_layout.addWidget(self.sample)
        self.preview = _LocalPreview()
        self.preview.setToolTip(self.text("frame_designer.hint.preview"))
        self.preview.setAccessibleName(self.text("frame_designer.preview"))
        self.preview.setOpenLinks(False)
        self.preview.setOpenExternalLinks(False)
        output_layout.addWidget(self.preview, 1)
        self.code_tabs = QTabWidget()
        self.outputs: dict[str, QPlainTextEdit] = {}
        formats = ("CSS", "HTML", "WP_HTML", "Markdown") if mode == EditMode.MARKDOWN else ("CSS", "HTML", "WP_HTML")
        if self.existing is not None and self.existing.role:
            formats = ("CSS", "Markdown")
        for format_name in formats:
            output = QPlainTextEdit()
            output.setToolTip(self.text("frame_designer.hint.code"))
            output.setReadOnly(True)
            self.code_tabs.addTab(output, format_name)
            self.outputs[format_name] = output
        output_layout.addWidget(self.code_tabs, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText(self.text("frame_designer.apply"))
        self.apply_button.setToolTip(self.text("frame_designer.hint.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.text("frame_designer.cancel"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setToolTip(self.text("frame_designer.hint.cancel"))
        for key, role, action in (
            ("copy", QDialogButtonBox.ButtonRole.ActionRole, self._copy),
            ("reset_existing" if self.existing is not None else "reset",
             QDialogButtonBox.ButtonRole.ResetRole, self._reset_design),
        ):
            button = buttons.addButton(self.text("frame_designer." + key), role)
            button.setToolTip(self.text("frame_designer.hint." + ("copy" if key == "copy" else "reset")))
            button.clicked.connect(action)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.presets.currentIndexChanged.connect(self._select_preset)
        self.alignment.currentIndexChanged.connect(self._refresh)
        self.marker_role.currentIndexChanged.connect(self._refresh)
        self.sample.textChanged.connect(self._refresh)
        self.preview_width.currentIndexChanged.connect(self._refresh)
        self._last_preview_viewport_size: QSize | None = None
        self._preview_resize_timer = QTimer(self)
        self._preview_resize_timer.setSingleShot(True)
        self._preview_resize_timer.timeout.connect(self._refresh_for_preview_resize)
        self.preview.resized.connect(self._queue_preview_resize)
        self._load_design(self.design)
        if self.existing is not None:
            self.code_tabs.setCurrentIndex(self.code_tabs.count() - (2 if mode == EditMode.HTML else 1))
        self._diagnostic("open", status="completed", existing_frame=self.existing is not None)

    def _diagnostic(self, operation: str, *, status: str, **context: object) -> None:
        # Never record source text, paths, CSS, exception messages or selected content.
        get_logger().info(
            "Frame designer diagnostic", action="frame_designer." + operation,
            status=status, category="frame_designer", context={"dialog_id": self._diagnostic_id, **context},
        )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress and watched in self._diagnostic_controls:
            now = monotonic()
            if now - self._diagnostic_last.get("click", -2.0) >= 1.0:
                self._diagnostic_last["click"] = now
                self._diagnostic("width_click", status="started", edge=self._diagnostic_controls[watched])
        return super().eventFilter(watched, event)

    def _queue_preview_resize(self) -> None:
        self._diagnostic_resize_count += 1
        if self._diagnostic_resize_count in (100, 1000, 10000):
            self._diagnostic("preview_resize", status="count", count=self._diagnostic_resize_count)
        self._preview_resize_timer.start()

    def _refresh_with_diagnostics(self, reason: str, edge: str = "", width: float | None = None) -> None:
        now = monotonic()
        if now - self._diagnostic_last.get(reason, -2.0) < 1.0:
            self._refresh()
            return
        self._diagnostic_last[reason] = now
        self._diagnostic_active = True
        self._diagnostic("refresh", status="started", reason=reason, edge=edge, width_px=width,
                         preview_width=self.preview.viewport().width(), preview_height=self.preview.viewport().height())
        try:
            self._refresh()
        except Exception as error:
            self._diagnostic("refresh", status="failed", reason=reason, error_type=type(error).__name__)
            raise
        else:
            self._diagnostic("refresh", status="completed", reason=reason, elapsed_ms=round((monotonic() - now) * 1000))
        finally:
            self._diagnostic_active = False

    def _refresh_for_preview_resize(self) -> None:
        # setHtml() can hide and restore scrollbars, producing resize events
        # even when the final viewport size did not change.
        size = self.preview.viewport().size()
        if size == self._last_preview_viewport_size:
            return
        self._last_preview_viewport_size = QSize(size)
        self._refresh_with_diagnostics("resize")

    def _form(self, key: str) -> QFormLayout:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        scroll.setWidget(panel)
        self.sections.addTab(scroll, self.text("frame_designer." + key))
        return QFormLayout(panel)

    def _color_control(self, line: QLineEdit) -> QWidget:
        pane = QWidget()
        row = QHBoxLayout(pane)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(line, 1)
        pick = QPushButton(self.text("frame_designer.color"))
        pick.setToolTip(line.toolTip() or self.text("frame_designer.hint.units.color"))
        row.addWidget(pick)
        pick.clicked.connect(lambda: self._pick_color(line))
        line.textChanged.connect(lambda value: pick.setStyleSheet(
            f"border-bottom: 4px solid {value};" if valid_field("color", value) and value else ""
        ))
        self.color_buttons[line] = pick
        return pane

    def _field_hint(self, name: str) -> str:
        hint = self.text("frame_designer.hint.field." + name)
        if name in FIELD_CHOICES:
            return hint
        unit = {"color": "color", "background-color": "color", "font-family": "family",
                "margin": "margin", "padding": "box", "border-radius": "corners", "gap": "gap",
                "letter-spacing": "spacing", "line-height": "line", "tab-size": "tab", "font-size": "font"}.get(name, "size")
        return hint + "\n" + self.text("frame_designer.hint.units." + unit)

    @staticmethod
    def _hint_row(form: QFormLayout, title: str, control: QWidget, hint: str) -> None:
        label = QLabel(title)
        label.setToolTip(hint)
        control.setToolTip(hint)
        form.addRow(label, control)

    def _pick_color(self, line: QLineEdit) -> None:
        selected = QColorDialog.getColor(QColor(line.text()), self)
        if selected.isValid():
            line.setText(selected.name())

    def _add_border(self, form: QFormLayout, side: int | None) -> None:
        panel = QWidget()
        row = QHBoxLayout(panel)
        row.setContentsMargins(0, 0, 0, 0)
        width, style, color = QDoubleSpinBox(), QComboBox(), QLineEdit()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 200)
        slider.setMinimumWidth(38)
        width.setRange(0, 9999)
        width.setMaximumWidth(92)
        width.setSuffix(" px")
        width.setAccessibleName("border-width")
        slider.setAccessibleName("border-width")
        width_hint = self.text("frame_designer.hint.border_width")
        for control in (width, width.lineEdit(), slider):
            if control is not None:
                control.setToolTip(width_hint)
        style.setToolTip(self.text("frame_designer.hint.border_style"))
        color.setToolTip(self.text("frame_designer.hint.units.color"))
        edge = "all" if side is None else SIDES[side]
        for control in (width, width.lineEdit(), slider):
            if control is not None:
                self._diagnostic_controls[control] = edge
                control.installEventFilter(self)
        slider.valueChanged.connect(lambda value: width.setValue(value / 10))
        width.valueChanged.connect(lambda value: self._sync_slider(slider, value))
        style.addItems(BORDER_STYLES)
        style.setMinimumWidth(72)
        color.setPlaceholderText("#999999")
        color.setMinimumWidth(72)
        row.addWidget(slider, 1)
        row.addWidget(width)
        row.addWidget(style)
        row.addWidget(self._color_control(color), 1)
        self.border_controls.append((width, style, color))
        self.border_sliders.append(slider)
        self._hint_row(form, self.text("frame_designer." + ("all" if side is None else SIDES[side])), panel,
                       self.text("frame_designer.hint.border_all" if side is None else "frame_designer.hint.border_side"))
        width.valueChanged.connect(lambda value: self._border_changed(side, "width", value))
        style.currentTextChanged.connect(lambda value: self._border_changed(side, "style", value))
        color.textChanged.connect(lambda value: self._border_changed(side, "color", value))

    def _sync_slider(self, slider: QSlider, value: float) -> None:
        with QSignalBlocker(slider):
            slider.setValue(round(value * 10))

    def _border_changed(self, side: int | None, key: str, value: str | float) -> None:
        if key == "color" and (not isinstance(value, str) or not value or not valid_field("color", value)):
            self._refresh()
            return
        self.design = self.design.update_borders(side, **{key: value})
        if side is None:
            for border, controls in zip(self.design.borders, self.border_controls[1:], strict=True):
                width, style, color = controls
                widget, current = {"width": (width, border.width), "style": (style, border.style),
                                   "color": (color, border.color)}[key]
                with QSignalBlocker(widget):
                    if isinstance(widget, QDoubleSpinBox):
                        widget.setValue(float(current))
                    elif isinstance(widget, QComboBox):
                        widget.setCurrentText(str(current))
                    else:
                        widget.setText(str(current))
                if isinstance(widget, QLineEdit):
                    self.color_buttons[widget].setStyleSheet(f"border-bottom: 4px solid {current};")
            if key == "width":
                for slider in self.border_sliders[1:]:
                    self._sync_slider(slider, float(value))
        if key == "width":
            self._refresh_with_diagnostics("border_width", "all" if side is None else SIDES[side], float(value))
        else:
            self._refresh()

    def _reset_edges(self) -> None:
        width, style, color = self.border_controls[0]
        if color.text() and valid_field("color", color.text()):
            self._load_design(self.design.update_borders(
                None, width=width.value(), style=style.currentText(), color=color.text(),
            ))

    def _select_preset(self) -> None:
        design = frame_preset(self.presets.currentData(), markdown=self.mode == EditMode.MARKDOWN)
        self._load_design(design)

    def _reset_design(self) -> None:
        if self.existing is not None:
            self._load_design(self.existing.design)
        else:
            self._select_preset()

    def _load_design(self, design: FrameDesign) -> None:
        if self.existing is not None and self.existing.outer is None:
            design = replace(design, alignment=self.existing.design.alignment)
        self.design = design
        for controls, slider, border in zip(
            self.border_controls, self.border_sliders, (design.borders[0], *design.borders), strict=True,
        ):
            width, style, color = controls
            with QSignalBlocker(width), QSignalBlocker(style), QSignalBlocker(color):
                width.setValue(border.width)
                style.setCurrentText(border.style)
                color.setText(border.color)
            self._sync_slider(slider, border.width)
            self.color_buttons[color].setStyleSheet(f"border-bottom: 4px solid {border.color};")
        for name, widget in self.fields.items():
            value = design.fields.get(name, "")
            with QSignalBlocker(widget):
                if isinstance(widget, QComboBox):
                    widget.setCurrentIndex(widget.findData(value))
                else:
                    widget.setText(value)
            if isinstance(widget, QLineEdit) and widget in self.color_buttons:
                self.color_buttons[widget].setStyleSheet(f"border-bottom: 4px solid {value};" if value else "")
        with QSignalBlocker(self.alignment):
            self.alignment.setCurrentIndex(self.alignment.findData(design.alignment))
        self._refresh()

    def _refresh(self) -> None:
        self.replacement = None
        self.existing_edits = ()
        self.apply_button.setEnabled(False)
        self.mixed.setText(
            self.text("frame_designer.mixed") if len(set(self.design.borders)) > 1 else ""
        )
        fields = {
            name: (widget.currentData() or "" if isinstance(widget, QComboBox) else widget.text().strip())
            for name, widget in self.fields.items()
        }
        invalid = next((name for name, value in fields.items() if not valid_field(name, value)), None)
        if invalid is None and any(not color.text() or not valid_field("color", color.text())
                                   for _, _, color in self.border_controls):
            invalid = "border-color"
        if invalid is not None:
            self.status.setText(self.text("frame_designer.invalid", field=invalid))
            return
        self.design = replace(self.design, fields=fields, alignment=self.alignment.currentData())
        outer, inner = self.design.css()
        if self.existing is None:
            body = self.body if self.mode != EditMode.MARKDOWN else escape(self.body).replace("\n", "<br>\n")
            html = self.design.html(body)
            wordpress = wp_html(html) if "<!-- wp:" not in body and "<!-- /wp:" not in body else ""
            for name, code in (("CSS", f"/* Outer */\n{outer}\n\n/* Inner */\n{inner}"),
                               ("HTML", html), ("WP_HTML", wordpress)):
                self.outputs[name].setPlainText(code)
        preview_body = escape(self.sample.toPlainText()).replace("\n", "<br>")
        # Qt's rich-text engine supports borders on table cells, while it
        # ignores several browser box properties on ordinary div elements.
        # Native Qt table geometry remains authoritative for text; its square
        # decoration is transparent so the viewport can paint rounded corners.
        preview_design = replace(self.design, fields=fields | {"background-color": "transparent"},
                                 borders=tuple(replace(border, color="transparent") for border in self.design.borders))
        preview_style = escape(preview_design.css()[1], quote=True)
        preview_html = (
            f'<table align="{self.design.alignment}" cellspacing="0" style="margin: 0;">'
            f'<tr><td style="{preview_style}">{preview_body}</td></tr></table>'
        )
        self.preview.setMaximumWidth(self.preview_width.currentData() or 16777215)
        if self._diagnostic_active:
            self._diagnostic("preview_html", status="started")
        self.preview.setHtml(preview_html)
        if self._diagnostic_active:
            self._diagnostic("preview_html", status="completed")
            self._diagnostic("preview_geometry", status="started")
        self._apply_preview_dimensions(fields)
        self.preview.set_design(self.design)
        if self._diagnostic_active:
            self._diagnostic("preview_geometry", status="completed")
        if self.existing is not None:
            self._refresh_existing()
            return
        role = self.marker_role.currentData() or "BOX"
        if "Markdown" in self.outputs and self.body.strip():
            try:
                markdown = self.design.markdown(self.body, role)
            except FrameError:
                markdown = ""
            self.outputs["Markdown"].setPlainText(markdown)
        if self.target is None:
            self.status.setText(self.text("frame_designer." + self.target_error))
            return
        try:
            self.replacement = self.target.render(self.design, role)
        except FrameError as error:
            self.status.setText(self.text("frame_designer." + str(error)))
        else:
            self.status.setText(self.text("frame_designer.preview_note"))
            self.apply_button.setText(self.text("frame_designer.apply" if self.body else "frame_designer.empty"))
            self.apply_button.setEnabled(True)

    def _apply_preview_dimensions(self, fields: dict[str, str]) -> None:
        """Set table geometry explicitly: Qt ignores CSS width/height on td."""
        frames = self.preview.document().rootFrame().begin()
        table = None
        while not frames.atEnd():
            frame = frames.currentFrame()
            if isinstance(frame, QTextTable):
                table = frame
                break
            frames += 1
        if table is None:
            return
        viewport = self.preview.viewport().size()
        font = self.preview.font()
        root_size = font.pixelSize() if font.pixelSize() > 0 else font.pointSizeF() * self.preview.logicalDpiY() / 72
        font_size = _preview_pixels(fields["font-size"], root_size, root_size, root_size)
        if font_size is None:
            font_size = root_size
        format_ = table.format()
        natural_rect = self.preview.document().documentLayout().frameBoundingRect(table)
        for axis, reference in (("width", float(viewport.width())), ("height", float(viewport.height()))):
            desired = _preview_pixels(fields[axis], reference, font_size, root_size)
            lower = _preview_pixels(fields["min-" + axis], reference, font_size, root_size)
            upper = _preview_pixels(fields["max-" + axis], reference, font_size, root_size)
            if desired is None:
                if lower is None and upper is None:
                    continue
                desired = natural_rect.width() if axis == "width" else natural_rect.height()
            if upper is not None:
                desired = min(desired, upper)
            if lower is not None:
                desired = max(desired, lower)
            if axis == "width":
                format_.setWidth(QTextLength(QTextLength.Type.FixedLength, desired))
            else:
                format_.setHeight(QTextLength(QTextLength.Type.FixedLength, desired))
        table.setFormat(format_)

    def _refresh_existing(self) -> None:
        assert self.existing is not None
        try:
            self.existing_edits = self.existing.edits(self.source, self.design)
        except FrameError as error:
            self.status.setText(self.text("frame_designer." + str(error)))
            return
        start, end = self.existing.start, self.existing.end
        updated = self.source[start:end]
        for edit in reversed(self.existing_edits):
            updated = updated[:edit.start - start] + edit.text + updated[edit.end - start:]
        self.outputs["CSS"].setPlainText(self.existing.css_after(self.existing_edits))
        if self.existing.role:
            self.outputs["Markdown"].setPlainText(updated)
        else:
            self.outputs["HTML"].setPlainText(updated)
            self.outputs["WP_HTML"].setPlainText(
                "" if "<!-- wp:" in updated or "<!-- /wp:" in updated else wp_html(updated)
            )
        self.apply_button.setText(self.text("frame_designer.apply_existing"))
        self.apply_button.setEnabled(bool(self.existing_edits))
        self.status.setText(self.text("frame_designer.existing_note"))

    def _preset_file(self, save: bool) -> None:
        choose = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
        name, _ = choose(self, self.text("frame_designer.export" if save else "frame_designer.import"), "", "JSON (*.json)")
        if not name:
            return
        path = Path(name)
        try:
            if save:
                if not path.suffix:
                    path = path.with_suffix(".json")
                    if path.exists():
                        self.status.setText(self.text("frame_designer.preset_error"))
                        return
                FileManager().save_text(path, self.design.to_json())
            else:
                self._load_design(FrameDesign.from_json(FileManager().load_text(path)))
        except (OSError, UnicodeError, FrameError, FileReadRejected):
            self.status.setText(self.text("frame_designer.preset_error"))

    def _copy(self) -> None:
        name = self.code_tabs.tabText(self.code_tabs.currentIndex())
        if code := self.outputs[name].toPlainText():
            QApplication.clipboard().setText(code)
            self.status.setText(self.text("frame_designer.copied"))
