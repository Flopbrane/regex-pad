"""本文と共通の座標・基準幅で、サイズの独立した目盛りを描く。"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QPointF, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from editor.text_editor import TextEditor


class Ruler(QWidget):
    """半角基準文字0の幅を1単位とするルーラー。実文字数ではない。"""

    column_clicked = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.editor: TextEditor | None = None
        self._refresh_metrics()

    def set_editor(self, editor: TextEditor | None) -> None:
        if self.editor is not None:
            for signal, slot in (
                (self.editor.horizontalScrollBar().valueChanged, self.update),
                (self.editor.cursorPositionChanged, self.update),
                (self.editor.layout_metrics_changed, self._refresh_metrics),
            ):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        self.editor = editor
        if editor is not None:
            editor.horizontalScrollBar().valueChanged.connect(self.update)
            editor.cursorPositionChanged.connect(self.update)
            editor.layout_metrics_changed.connect(self._refresh_metrics)
        self._refresh_metrics()

    def _refresh_metrics(self) -> None:
        label_font = QFont(self.editor.font() if self.editor is not None else self.font())
        label_font.setPointSizeF(9.0)
        self.setFont(label_font)
        metrics = QFontMetricsF(label_font, self)
        self.setFixedHeight(math.ceil(metrics.height() * 1.6 + 6))
        self.update()

    def text_origin_x(self) -> float:
        if self.editor is None:
            return 0.0
        viewport_left = self.mapFromGlobal(self.editor.viewport().mapToGlobal(QPoint(0, 0))).x()
        return viewport_left + self.editor.text_origin_x()

    def column_at_x(self, x_position: int) -> int | None:
        if self.editor is None:
            return None
        return max(1, round((x_position - self.text_origin_x()) / self.editor.reference_character_width()))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # pylint: disable=invalid-name
        column = self.column_at_x(round(event.position().x()))
        if column is not None:
            self.column_clicked.emit(column)
        super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor("#f7f7f7"))
        painter.setPen(QColor("#d0d0d0"))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        if self.editor is None:
            return
        painter.setFont(self.font())
        metrics = QFontMetricsF(self.font(), self)
        unit = self.editor.reference_character_width()
        origin = self.text_origin_x()
        viewport_left = self.mapFromGlobal(self.editor.viewport().mapToGlobal(QPoint(0, 0))).x()
        painter.setClipRect(viewport_left, 0, max(0, self.width() - viewport_left), self.height())
        first = max(0, math.floor((viewport_left - origin) / unit))
        last = max(first, math.ceil((self.width() - origin) / unit))
        for column in range(first, last + 1):
            step = 10 if self.editor.ruler_width_mode == "pixel" else 1
            guide = self.editor.fixed_column_wrap_enabled and column == self.editor.fixed_column_wrap_column
            if column % step and not guide:
                continue
            x = origin + column * unit
            painter.setPen(QColor("#1f9d55" if guide else "#606060"))
            tick_height = metrics.height() * (0.6 if column % 10 == 0 else 0.3)
            painter.drawLine(QPointF(x, 0 if guide else self.height() - tick_height - 1), QPointF(x, self.height() - 1))
            label_step = 100 if self.editor.ruler_width_mode == "pixel" else 10
            if column > 0 and column % label_step == 0:
                painter.setPen(QColor("#606060"))
                painter.drawText(QPointF(x + 2, 2 + metrics.ascent()), str(column))
