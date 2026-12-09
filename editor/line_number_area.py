"""エディター左側に行番号を表示する欄を提供する。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QMouseEvent, QPaintEvent, QTextCursor
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from editor.text_editor import TextEditor


class LineNumberArea(QWidget):
    """行番号の描画と行選択をエディターへ渡す欄。"""
    def __init__(self, editor: TextEditor) -> None:
        """行番号欄をエディターに関連付ける。"""
        super().__init__(editor)
        self.editor = editor
        self._drag_anchor: QTextCursor | None = None
        self.editor.textChanged.connect(self._cancel_drag)

    def _cancel_drag(self) -> None:
        """本文の変更後に古い選択起点を使用しない。"""
        self._drag_anchor = None

    def sizeHint(self) -> QSize:
        """行番号欄に必要な幅を返す。"""
        return self.editor.line_number_area_size_hint()

    def paintEvent(self, event: QPaintEvent) -> None:
        """行番号の描画をエディターに委ねる。"""
        self.editor.paint_line_number_area(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """クリック位置から該当する行を選ぶ。"""
        if event.button() != Qt.MouseButton.LeftButton:
            self._cancel_drag()
            super().mousePressEvent(event)
            return
        self._drag_anchor = self.editor.select_line_at_view_y(round(event.position().y()))
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """起点の行からドラッグ先までを行単位で選択する。"""
        if self._drag_anchor is None or not event.buttons() & Qt.MouseButton.LeftButton:
            self._cancel_drag()
            super().mouseMoveEvent(event)
            return
        self.editor.extend_line_selection(self._drag_anchor, round(event.position().y()))
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._cancel_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)
