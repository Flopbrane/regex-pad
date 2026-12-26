"""Offline frame preview: QTextDocument text with locally painted rounded borders."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QResizeEvent,
    QTextTable,
)
from PySide6.QtWidgets import QTextBrowser

from editor.frame_designer import FrameDesign


def preview_pixels(value: str, reference: float, font_size: float, root_size: float) -> float | None:
    """Resolve only units supported by the frame designer's input validator."""
    if value == "0":
        return 0.0
    for unit, factor in (("px", 1.0), ("rem", root_size), ("em", font_size), ("%", reference / 100)):
        if value.endswith(unit):
            return float(value[:-len(unit)]) * factor
    return None


def rounded_path(rect: QRectF, radii: list[tuple[float, float]]) -> QPainterPath:
    """Build CSS-order corners, scaling overlapping radii to fit the box."""
    width, height = max(0.0, rect.width()), max(0.0, rect.height())
    tl, tr, br, bl = radii
    factor = min([1.0, *(length / total for length, total in (
        (width, tl[0] + tr[0]), (width, bl[0] + br[0]),
        (height, tl[1] + bl[1]), (height, tr[1] + br[1]),
    ) if total > 0)])
    tl, tr, br, bl = [(x * factor, y * factor) for x, y in radii]
    left, right, top, bottom = rect.left(), rect.right(), rect.top(), rect.bottom()
    path = QPainterPath(QPointF(left + tl[0], top))
    k = 0.5522847498
    path.lineTo(right - tr[0], top)
    path.cubicTo(right - tr[0] * (1 - k), top, right, top + tr[1] * (1 - k), right, top + tr[1])
    path.lineTo(right, bottom - br[1])
    path.cubicTo(right, bottom - br[1] * (1 - k), right - br[0] * (1 - k), bottom, right - br[0], bottom)
    path.lineTo(left + bl[0], bottom)
    path.cubicTo(left + bl[0] * (1 - k), bottom, left, bottom - bl[1] * (1 - k), left, bottom - bl[1])
    path.lineTo(left, top + tl[1])
    path.cubicTo(left, top + tl[1] * (1 - k), left + tl[0] * (1 - k), top, left + tl[0], top)
    path.closeSubpath()
    return path


class LocalFramePreview(QTextBrowser):
    """Keep native text geometry/selection while drawing CSS corner decoration."""

    resized = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.design: FrameDesign | None = None

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resized.emit()

    def loadResource(self, type: int, name: QUrl) -> object:
        """Do not load resources from sample text or generated preview HTML."""
        return None

    def set_design(self, design: FrameDesign) -> None:
        self.design = design
        self.viewport().update()

    def frame_rect(self) -> QRectF | None:
        frames = self.document().rootFrame().begin()
        while not frames.atEnd():
            frame = frames.currentFrame()
            if isinstance(frame, QTextTable):
                rect = self.document().documentLayout().frameBoundingRect(frame)
                # Qt reports this single-cell table at its first text position,
                # although the returned size already includes padding/borders.
                cell = frame.cellAt(0, 0).format().toTableCellFormat()
                rect.translate(-cell.leftPadding() - cell.leftBorder(),
                               -cell.topPadding() - cell.topBorder())
                return rect
            frames += 1
        return None

    def corner_radii(self, rect: QRectF) -> list[tuple[float, float]]:
        assert self.design is not None
        values = self.design.fields.get("border-radius", "").split() or ["0"]
        if len(values) == 1:
            values *= 4
        elif len(values) == 2:
            values *= 2
        elif len(values) == 3:
            values.append(values[1])
        font = self.font()
        root_size = font.pixelSize() if font.pixelSize() > 0 else font.pointSizeF() * self.logicalDpiY() / 72
        font_size = preview_pixels(self.design.fields.get("font-size", ""), root_size, root_size, root_size)
        if font_size is None:
            font_size = root_size
        return [(preview_pixels(value, rect.width(), font_size, root_size) or 0.0,
                 preview_pixels(value, rect.height(), font_size, root_size) or 0.0) for value in values]

    def _paint_frame(self, painter: QPainter, rect: QRectF) -> None:
        assert self.design is not None
        radii = self.corner_radii(rect)
        painter.fillPath(rounded_path(rect, radii), QColor(self.design.fields.get("background-color") or "transparent"))
        corners = [rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft()]
        for index, border in enumerate(self.design.borders):
            if border.style == "none" or border.width <= 0:
                continue
            painter.save()
            clip = QPainterPath()
            clip.addPolygon(QPolygonF([corners[index], corners[(index + 1) % 4], rect.center()]))
            painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            strokes = ((border.width / 3, border.width / 6), (border.width / 3, border.width * 5 / 6)) if border.style == "double" else ((border.width, border.width / 2),)
            for width, inset in strokes:
                pen = QPen(QColor(border.color), width)
                pen.setStyle({"dashed": Qt.PenStyle.DashLine, "dotted": Qt.PenStyle.DotLine}.get(border.style, Qt.PenStyle.SolidLine))
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                inner = rect.adjusted(inset, inset, -inset, -inset)
                if inner.width() > 0 and inner.height() > 0:
                    painter.drawPath(rounded_path(inner, [(max(0.0, x - inset), max(0.0, y - inset)) for x, y in radii]))
            painter.restore()

    def paintEvent(self, event: QPaintEvent) -> None:
        rect = self.frame_rect()
        if self.design is None or rect is None:
            super().paintEvent(event)
            return
        painter = QPainter(self.viewport())
        try:
            painter.fillRect(event.rect(), self.palette().base())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            dx, dy = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
            painter.translate(-dx, -dy)
            self._paint_frame(painter, rect)
            context = QAbstractTextDocumentLayout.PaintContext()
            context.palette = self.palette()
            context.clip = QRectF(event.rect()).translated(dx, dy)
            if self.textCursor().hasSelection():
                selection = QAbstractTextDocumentLayout.Selection()
                selection.cursor = self.textCursor()
                selection.format.setBackground(self.palette().highlight())
                selection.format.setForeground(self.palette().highlightedText())
                context.selections = [selection]
            self.document().documentLayout().draw(painter, context)
        finally:
            painter.end()
