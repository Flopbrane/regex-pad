# pylint: disable=E0611,W0611,C0301,C0103
"""メインのテキストエディタウィジェットを提供するモジュール"""
from __future__ import annotations

import math
import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from typing import cast

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QHelpEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QSyntaxHighlighter,
    QTextBlock,
    QTextBlockUserData,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextLine,
    QTextOption,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QTextEdit

from editor.edit_mode import HTML_MODES, EditMode
from editor.inline_color import ColorContext, find_colors, markdown_marker_colors
from editor.javascript_syntax import JavaScriptState, javascript_spans
from editor.json_syntax import JsonState, json_syntax_spans
from editor.line_number_area import LineNumberArea
from editor.script_markers import COLORS, ScriptMarkers
from editor.search_marker_area import SearchMarkerArea
from editor.syntax_colors import normalize_syntax_profiles, syntax_palette
from html_attribute_quotes import find_unclosed_attribute_quotes
from search.search_engine import SearchMatch


@dataclass(frozen=True)
class VisibleWhitespaceMark:
    """スペースの可視化マークの位置とマーク文字を表すデータクラス"""
    text_position: int
    marker: str


class InlineColorData(QTextBlockUserData):
    """行内の色コードとUTF-16での開始位置を保持する。"""

    def __init__(self, colors: list[tuple[int, str]]) -> None:
        """行内で検出した色コードとQtの文字位置を保持する。"""
        super().__init__()
        self.colors = colors


class JsonBlockData(QTextBlockUserData):
    """Only the current block's JSON state; no historical state cache."""

    def __init__(self, state: JsonState) -> None:
        super().__init__()
        self.state = state


class HtmlSyntaxHighlighter(QSyntaxHighlighter):
    """HTMLの構文を強調表示するためのQSyntaxHighlighterのサブクラス"""
    NORMAL = 0
    TAG = 1
    SINGLE_QUOTED_ATTRIBUTE = 2
    DOUBLE_QUOTED_ATTRIBUTE = 3
    COMMENT = 4
    WORDPRESS_COMMENT = 5
    SWATCH_SPACE = 16
    TAG_START: re.Pattern[str] = re.compile(r"</?[A-Za-z][A-Za-z0-9:-]*(?=[\s/>]|$)")
    WORDPRESS_COMMENT_START: re.Pattern[str] = re.compile(r"<!--\s*/?wp:")

    def __init__(self, document: QTextDocument) -> None:
        """HTMLのタグとコメントを色付けする書式を初期化する。"""
        super().__init__(document)
        self.enabled = True
        self.javascript = False
        self.inline_color_enabled = False
        self.markdown = False
        self.stylesheet = False
        self.json_mode = False
        self.jsonl_mode = False
        self.syntax_profile = "standard"
        self.json_formats: dict[str, QTextCharFormat] = {}
        self._json_generation = 0
        self.tag_format = QTextCharFormat()
        self.tag_format.setForeground(QColor("#0b5cad"))
        self._quote_spans: dict[int, list[tuple[int, int, bool]]] = {}
        self.comment_format = QTextCharFormat()
        self.comment_format.setForeground(QColor("#667085"))
        self.string_format = QTextCharFormat()
        self.number_format = QTextCharFormat()
        self.set_script_background("#ffffff")
        document.contentsChange.connect(self._update_attribute_quotes)

    def _attribute_quote_spans(self) -> dict[int, list[tuple[int, int, bool]]]:
        """Map shared HTML recovery offsets to the affected Qt text blocks."""
        if not self.enabled or self.json_mode or self.javascript:
            return {}
        source = self.document().toPlainText()
        issues = find_unclosed_attribute_quotes(source)
        if not issues:
            return {}
        line_starts = [0, *(match.end() for match in re.finditer("\n", source))]
        spans: dict[int, list[tuple[int, int, bool]]] = {}
        for issue in issues:
            first = bisect_right(line_starts, issue.opening) - 1
            last = bisect_right(line_starts, issue.insertion) - 1
            for line in range(first, last + 1):
                start = issue.opening - line_starts[line] if line == first else 0
                end = (issue.insertion - line_starts[line] + int(issue.has_tag_end)
                       if line == last else line_starts[line + 1] - line_starts[line] - 1)
                spans.setdefault(line, []).append((start, end, line == last))
        return spans

    def _update_attribute_quotes(self, _position: int, removed: int, added: int) -> None:
        if not (removed or added):
            return
        previous = self._quote_spans
        self._quote_spans = self._attribute_quote_spans()
        for line in sorted(previous.keys() | self._quote_spans.keys()):
            if previous.get(line) != self._quote_spans.get(line):
                block = self.document().findBlockByNumber(line)
                if block.isValid():
                    self.rehighlightBlock(block)

    def rehighlight(self) -> None:
        self._quote_spans = self._attribute_quote_spans()
        super().rehighlight()

    def set_script_background(self, color_code: str) -> None:
        """現在の背景色に合わせてJavaScriptの補助色を設定する。"""
        dark = QColor(color_code).lightness() < 128
        self.string_format.setForeground(QColor("#a5d6a7" if dark else "#17663e"))
        self.number_format.setForeground(QColor("#ffcc80" if dark else "#8b4500"))
        self.json_formats = {}
        for role, value in syntax_palette(self.syntax_profile, color_code).items():
            char_format = QTextCharFormat()
            char_format.setForeground(QColor(value))
            self.json_formats[role] = char_format

    def _highlight_json(self, text: str) -> None:
        """Propagate only when container state changes, with bounded per-block data."""
        previous_data = self.currentBlock().previous().userData()
        state = previous_data.state if isinstance(previous_data, JsonBlockData) and not self.jsonl_mode else ()
        spans, state = json_syntax_spans(text, state)
        old_data = self.currentBlockUserData()
        if isinstance(old_data, JsonBlockData) and old_data.state == state:
            identifier = self.currentBlockState()
        else:
            self._json_generation = self._json_generation % (2**31 - 2) + 1
            identifier = self._json_generation
            self.setCurrentBlockUserData(JsonBlockData(state))
        self.setCurrentBlockState(identifier)
        offsets = [0]
        for character in text:
            offsets.append(offsets[-1] + (2 if ord(character) > 0xffff else 1))
        for start, end, role in spans:
            self.setFormat(offsets[start], offsets[end] - offsets[start], self.json_formats[role])

    def set_tag_color(self, color_code: str) -> None:
        """HTMLタグの色を設定するメソッド"""
        color = QColor(color_code)
        self.tag_format.setForeground(color if color.isValid() else QColor("#0b5cad"))
        self.rehighlight()

    def set_core_block_color(self, color_code: str) -> None:
        """WordPressのコアブロックコメントの色を設定するメソッド"""
        color = QColor(color_code)
        self.comment_format.setForeground(
            color if color.isValid() else QColor("#667085")
        )
        self.rehighlight()

    def set_enabled(self, enabled: bool) -> None:
        """構文強調表示の有効/無効を設定するメソッド"""
        self.enabled: bool = enabled
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # pylint: disable=invalid-name
        """HTMLの色付けと、色見本用の表示幅を更新する。"""
        previous = max(self.previousBlockState(), 0)
        if (self.json_mode or self.javascript) and self.syntax_profile == "off":
            self.setCurrentBlockState(0)
            if self.currentBlockUserData() is not None:
                self.setCurrentBlockUserData(None)  # pyright: ignore[reportArgumentType]
            return
        if self.json_mode:
            self._highlight_json(text)
            return
        if self.javascript:
            self._highlight_javascript(text, previous)
            return
        self._highlight_html(text, previous & 7)
        if not self.inline_color_enabled:
            if self.currentBlockUserData() is not None:
                self.setCurrentBlockUserData(None)  # pyright: ignore[reportArgumentType]
            return
        markdown = self.markdown
        marker_colors: list[tuple[int, str]] = []
        fence_state = 0
        if markdown:
            marker_colors, fence_state = markdown_marker_colors(text, previous >> 20)
        if markdown and (fence_state or previous >> 20):
            colors, context, depth = [], ColorContext.HTML, 0
        else:
            colors, context, depth = find_colors(
                text, ColorContext((previous >> 3) & 15), (previous >> 7) & 8191,
                stylesheet=self.stylesheet,
            )
            colors = sorted([*colors, *marker_colors])
        self.setCurrentBlockState(
            self.currentBlockState() | (int(context) << 3) | (depth << 7) | (fence_state << 20)
        )
        offsets: list[tuple[int, str]] = []
        if colors:
            # 色コード間の文字だけを数え、Python位置をQtの位置へ変換する。
            qt_position = 0
            previous_start = 0
            for start, code in colors:
                qt_position += len(text[previous_start:start].encode("utf-16-le", errors="surrogatepass")) // 2
                previous_start = start
                offsets.append((qt_position, code))
                last_digit = qt_position + len(code) - 1
                char_format = self.format(last_digit)
                char_format.setFontLetterSpacingType(QFont.SpacingType.AbsoluteSpacing)
                char_format.setFontLetterSpacing(self.SWATCH_SPACE)
                self.setFormat(last_digit, 1, char_format)
        if offsets:
            self.setCurrentBlockUserData(InlineColorData(offsets))
        elif self.currentBlockUserData() is not None:
            self.setCurrentBlockUserData(None)  # pyright: ignore[reportArgumentType]

    def _highlight_javascript(self, text: str, previous: int) -> None:
        """字句の色と次行の状態を更新し、HTMLの表示データを破棄する。"""
        if self.currentBlockUserData() is not None:
            self.setCurrentBlockUserData(None)  # pyright: ignore[reportArgumentType]
        state = JavaScriptState(previous) if previous in set(JavaScriptState) else JavaScriptState.NORMAL
        spans, state = javascript_spans(text, state)
        self.setCurrentBlockState(state)
        if not spans:
            return
        offsets = [0]
        for character in text:
            offsets.append(offsets[-1] + (2 if ord(character) > 0xffff else 1))
        formats = {
            "keyword": self.tag_format, "literal": self.number_format, "number": self.number_format,
            "comment": self.comment_format, "string": self.string_format,
        }
        if self.syntax_profile == "vivid":
            formats = self.json_formats
        for start, end, category in spans:
            self.setFormat(offsets[start], offsets[end] - offsets[start], formats[category])

    def _highlight_html(self, text: str, state: int) -> None:
        """テキストブロックを強調表示するメソッド"""
        self.setCurrentBlockState(self.NORMAL)
        if not self.enabled:
            return
        # QTextLayout indexes UTF-16 code units, unlike Python string indexes.
        offsets: list[int] = [0]
        for character in text:
            offsets.append(offsets[-1] + (2 if ord(character) > 0xFFFF else 1))
        # An edit may move blocks before the quote map is refreshed.
        spans = [span for span in self._quote_spans.get(self.currentBlock().blockNumber(), [])
                 if span[1] <= len(text)]
        recovery_ends = iter(end for _, end, closes in spans if closes)
        recovery_end = next(recovery_ends, None)
        position: int = 0
        while position < len(text):
            if state in {self.TAG, self.SINGLE_QUOTED_ATTRIBUTE, self.DOUBLE_QUOTED_ATTRIBUTE}:
                while recovery_end is not None and recovery_end <= position:
                    recovery_end = next(recovery_ends, None)
                limit = recovery_end if recovery_end is not None else len(text)
                end, state = self._tag_end(text, position, state, limit)
                if end == recovery_end:
                    state = self.NORMAL
                self.setFormat(offsets[position], offsets[end] - offsets[position], self.tag_format)
                position = end
                continue
            if state in {self.COMMENT, self.WORDPRESS_COMMENT}:
                closing: int = text.find("-->", position)
                end: int = closing + 3 if closing >= 0 else len(text)
                if state == self.WORDPRESS_COMMENT:
                    self.setFormat(offsets[position], offsets[end] - offsets[position], self.comment_format)
                position = end
                if closing >= 0:
                    state = self.NORMAL
                continue
            position: int = text.find("<", position)
            if position < 0:
                break
            if text.startswith("<!--", position):
                state = (
                    self.WORDPRESS_COMMENT if self.WORDPRESS_COMMENT_START.match(text, position)
                    else self.COMMENT
                )
            elif self.TAG_START.match(text, position):
                state = self.TAG
            else:
                position += 1
        if spans:
            error_format = QTextCharFormat(self.tag_format)
            error_format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            error_format.setUnderlineColor(QColor("#d64545"))
            for start, end, _ in spans:
                self.setFormat(offsets[start], offsets[end] - offsets[start], error_format)
        self.setCurrentBlockState(state)

    def _tag_end(self, text: str, start: int, state: int, limit: int) -> tuple[int, int]:
        """固有タグの終了位置を見つけるためのヘルパーメソッド"""
        for position in range(start, limit):
            character: str = text[position]
            if state == self.SINGLE_QUOTED_ATTRIBUTE:
                if character == "'":
                    state = self.TAG
            elif state == self.DOUBLE_QUOTED_ATTRIBUTE:
                if character == '"':
                    state = self.TAG
            elif character == "'":
                state = self.SINGLE_QUOTED_ATTRIBUTE
            elif character == '"':
                state = self.DOUBLE_QUOTED_ATTRIBUTE
            elif character == ">":
                return position + 1, self.NORMAL
        return limit, state


class TextEditor(QPlainTextEdit):
    """テキストエディタウィジェットを提供するクラス"""
    line_head_selection_width = 8
    inline_color_clicked = Signal(int, str)
    diagnostic_hover_requested = Signal(QPoint, QPoint)
    layout_metrics_changed = Signal()

    def __init__(self) -> None:
        """編集欄、左右の補助欄、検索や表示のイベントを初期化する。"""
        super().__init__()
        self.script_markers = ScriptMarkers(self)
        self.edit_mode_override = EditMode.AUTO
        self.line_number_area = LineNumberArea(self)
        self.search_marker_area = SearchMarkerArea(self)
        self.line_number_area.installEventFilter(self)
        self.search_marker_area.installEventFilter(self)
        self.line_numbers_enabled = True
        self.search_matches: list[SearchMatch] = []
        self.search_exclusion_matches: list[SearchMatch] = []
        self.search_scope_bounds: tuple[int, int] | None = None
        self.current_search_match_bounds: tuple[int, int] | None = None
        self._search_position_map: dict[int, int] | None = None
        self._highlight_selection_bounds: tuple[int, int] | None = None
        self.search_marker_color = "#ffff00"
        self.current_match_marker_color = "#ff9900"
        self.search_scope_marker_color = "#dcecff"
        self.grammar_issue_lines: list[int] = []
        self.grammar_issue_background_color = "#ffe3e3"
        self.visible_spaces_enabled = False
        self.visible_tabs_enabled = False
        self.visible_newlines_enabled = False
        self.visible_space_marker_color = "#9a9a9a"
        self.visible_tab_marker_color = "#9ed8ff"
        self.visible_newline_marker_color = "#ff9900"
        self.word_wrap_enabled = False
        self.fixed_column_wrap_enabled = False
        self.fixed_column_wrap_column = 80
        self.ruler_width_mode = "half"
        self.editor_background_color = "#ffffff"
        self.editor_text_color = "#202124"
        self.html_tag_color = "#0b5cad"
        self.wordpress_core_block_color = "#667085"
        self.html_highlighter = HtmlSyntaxHighlighter(self.document())
        self.syntax_profiles: dict[str, str] = {}
        self.syntax_mode = EditMode.WORDPRESS

        self.setFont(QFont("Consolas", 11))
        self._apply_editor_colors()
        self.html_highlighter.set_script_background(self.editor_background_color)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self._apply_search_highlights)
        self.selectionChanged.connect(self._discard_departed_search_match)
        self.cursorPositionChanged.connect(self._discard_departed_search_match)
        self.textChanged.connect(self._clear_current_search_match)
        self.update_editor_margins()

    def set_word_wrap_enabled(self, enabled: bool) -> None:
        """ワードラップの有効/無効を設定するメソッド"""
        self.word_wrap_enabled: bool = enabled
        self._apply_line_wrap_mode()

    def set_fixed_column_wrap_options(self, *, enabled: bool, column: int, width_mode: str = "half") -> None:
        """固定カラムラップの有効/無効とカラム数を設定するメソッド"""
        self.fixed_column_wrap_enabled: bool = enabled
        self.fixed_column_wrap_column: int = max(1, column)
        self.ruler_width_mode = width_mode if width_mode in {"half", "full", "pixel"} else "half"
        self._apply_line_wrap_mode()
        self.update_editor_margins()
        self.viewport().update()

    def set_editor_colors(
        self,
        *,
        background_color: str,
        text_color: str,
        html_tag_color: str,
        wordpress_core_block_color: str = "#667085",
    ) -> None:
        """エディタの色を設定するメソッド"""
        self.editor_background_color: str = _valid_color_or_default(
            background_color,
            "#ffffff",
        )
        self.editor_text_color: str = _valid_color_or_default(text_color, "#202124")
        self.html_tag_color: str = _valid_color_or_default(html_tag_color, "#0b5cad")
        self.wordpress_core_block_color: str = _valid_color_or_default(
            wordpress_core_block_color,
            "#667085",
        )
        self._apply_editor_colors()
        self.html_highlighter.set_tag_color(self.html_tag_color)
        self.html_highlighter.set_core_block_color(self.wordpress_core_block_color)
        self._refresh_syntax_colors()

    def set_syntax_profiles(self, profiles: dict[str, str]) -> None:
        self.syntax_profiles = normalize_syntax_profiles(profiles)
        self._refresh_syntax_colors()

    def _refresh_syntax_colors(self) -> None:
        self.html_highlighter.syntax_profile = self.syntax_profiles.get(
            "json" if self.syntax_mode is EditMode.JSONL else self.syntax_mode.value, "standard"
        )
        self.html_highlighter.set_script_background(self.editor_background_color)
        self.html_highlighter.rehighlight()

    def _apply_editor_colors(self) -> None:
        """エディタの背景色とテキスト色を適用するヘルパーメソッド"""
        self.setStyleSheet(
            "QPlainTextEdit {"
            f" background-color: {self.editor_background_color};"
            f" color: {self.editor_text_color};"
            "}"
        )

    def _apply_line_wrap_mode(self) -> None:
        """行ラップモードを適用するヘルパーメソッド"""
        enabled: bool = self.word_wrap_enabled or self.fixed_column_wrap_enabled
        wrap_mode: QPlainTextEdit.LineWrapMode = (
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if enabled
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self.setLineWrapMode(wrap_mode)
        self.setWordWrapMode(
            QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
            if enabled
            else QTextOption.WrapMode.NoWrap
        )

    def set_line_numbers_enabled(self, enabled: bool) -> None:
        """行番号の有効/無効を設定するメソッド"""
        self.line_numbers_enabled: bool = enabled
        self.line_number_area.setVisible(enabled)
        self.update_line_number_area_width()

    def line_number_area_size_hint(self) -> QSize:
        """行番号エリアのサイズヒントを返すメソッド"""
        return QSize(self.line_number_area_width(), 0)

    def line_number_area_width(self) -> int:
        """行番号エリアの幅を返すメソッド"""
        if not self.line_numbers_enabled:
            return 0

        digits: int = len(str(max(1, self.blockCount())))
        space_width: int = self.fontMetrics().horizontalAdvance("9") * digits
        return 12 + space_width

    def search_marker_area_width(self) -> int:
        """検索マーカーエリアの幅を返すメソッド"""
        return 10

    def update_line_number_area_width(self) -> None:
        """行番号エリアの幅を更新するメソッド"""
        self.update_editor_margins()

    def update_editor_margins(self) -> None:
        """エディタのマージンを更新するメソッド"""
        left_margin: int = self.line_number_area_width()
        right_margin: int = self.search_marker_area_width() + self._fixed_wrap_extra_margin()
        self.setViewportMargins(
            left_margin,
            0,
            right_margin,
            0,
        )
        self.layout_metrics_changed.emit()

    def _fixed_wrap_extra_margin(self) -> int:
        """固定カラムラップのための追加マージンを計算するヘルパーメソッド"""
        if not self.fixed_column_wrap_enabled:
            return 0

        available_text_width: int = max(
            0,
            self.viewport().width() + self.viewportMargins().left()
            + self.viewportMargins().right()
            - self.line_number_area_width() - self.search_marker_area_width(),
        )
        target_text_width = math.ceil(
            self.fixed_column_wrap_pixel_width() + 2 * self.document().documentMargin()
        )
        return max(0, available_text_width - target_text_width)

    def reference_character_width(self) -> float:
        """文書と同じ描画デバイスで半角基準文字の幅を測る。"""
        if self.ruler_width_mode == "pixel":
            return 1.0
        character = "あ" if self.ruler_width_mode == "full" else "0"
        return max(1.0, QFontMetricsF(self.document().defaultFont(), self.viewport()).horizontalAdvance(character))

    def text_origin_x(self) -> float:
        """viewport座標における本文左端（文書余白・スクロールを含む）。"""
        return self.contentOffset().x() + self.document().documentMargin()

    def fixed_column_wrap_pixel_width(self) -> float:
        """固定カラムラップのピクセル幅を計算するヘルパーメソッド"""
        return max(
            1,
            self.reference_character_width() * self.fixed_column_wrap_column,
        )

    def fixed_column_wrap_line_x(self) -> int | None:
        """固定カラムラップのガイドラインのX座標を計算するヘルパーメソッド"""
        if not self.fixed_column_wrap_enabled:
            return None

        effective_width = min(
            self.fixed_column_wrap_pixel_width(),
            max(0.0, self.viewport().width() - 2 * self.document().documentMargin()),
        )
        x_position = round(self.text_origin_x() + effective_width)
        if x_position < 0 or x_position > self.viewport().width():
            return None
        return min(x_position, max(0, self.viewport().width() - 1))

    def update_line_number_area(self, rect: QRect, vertical_delta: int) -> None:
        """行番号エリアを更新するメソッド"""
        if vertical_delta:
            self.line_number_area.scroll(0, vertical_delta)
        else:
            self.line_number_area.update(
                0,
                rect.y(),
                self.line_number_area.width(),
                rect.height(),
            )

        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width()
        self.search_marker_area.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """リサイズイベントを処理するメソッド"""
        super().resizeEvent(event)
        self.update_editor_margins()
        content_rect: QRect = self.contentsRect()
        self.line_number_area.setGeometry(
            QRect(
                content_rect.left(),
                content_rect.top(),
                self.line_number_area_width(),
                content_rect.height(),
            )
        )
        marker_width: int = self.search_marker_area_width()
        self.search_marker_area.setGeometry(
            QRect(
                content_rect.right() - marker_width + 1,
                content_rect.top(),
                marker_width,
                content_rect.height(),
            )
        )

    def event(self, event: QEvent) -> bool:
        """固定桁折り返しでできた余白の上でもスクロールできるようにする。"""
        if (
            event.type() == QEvent.Type.Wheel
            and getattr(self, "fixed_column_wrap_enabled", False)
            and isinstance(event, QWheelEvent)
            and (event.angleDelta().y() or event.pixelDelta().y())
            and not self.viewport().geometry().contains(event.position().toPoint())
        ):
            QApplication.sendEvent(self.verticalScrollBar(), event)
            return event.isAccepted()
        result = super().event(event)
        if event.type() in (
            QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange,
            QEvent.Type.DevicePixelRatioChange,
        ) and hasattr(self, "fixed_column_wrap_enabled"):
            self.update_editor_margins()
        return result

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """ポインターが左右いずれかの欄にあるときもホイールでスクロールできるようにする。"""
        if (
            watched in (self.line_number_area, self.search_marker_area)
            and event.type() == QEvent.Type.Wheel
            and isinstance(event, QWheelEvent)
            and (event.angleDelta().y() or event.pixelDelta().y())
        ):
            QApplication.sendEvent(self.verticalScrollBar(), event)
            return event.isAccepted()
        return super().eventFilter(watched, event)

    def viewportEvent(self, event: QEvent) -> bool:
        """Qtのホバー待機が完了したときだけ、診断ヒントを要求する。"""
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            self.diagnostic_hover_requested.emit(event.pos(), event.globalPos())
            event.ignore()
            return True
        return super().viewportEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        """ペイントイベントを処理するメソッド"""
        super().paintEvent(event)
        self._paint_fixed_column_wrap_guide(event)
        self._paint_visible_whitespace(event)
        if self.html_highlighter.inline_color_enabled:
            with QPainter(self.viewport()) as painter:
                for rect, _, code in self._visible_inline_colors(event.rect()):
                    painter.fillRect(rect, QColor(code))
                    painter.setPen(self.palette().text().color())
                    painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """マウスプレスイベントを処理するメソッド"""
        if self.html_highlighter.inline_color_enabled and event.button() == Qt.MouseButton.LeftButton:
            point = event.position().toPoint()
            for _, start, code in self._visible_inline_colors(QRect(point, QSize(1, 1))):
                event.accept()
                self.inline_color_clicked.emit(start, code)
                return
        if (
            not self.line_numbers_enabled
            and event.button() == Qt.MouseButton.LeftButton
            and event.position().x() <= self.line_head_selection_width
        ):
            self.select_line_at_view_y(round(event.position().y()))
            event.accept()
            return
        super().mousePressEvent(event)

    def set_edit_mode(self, mode: EditMode, show_swatches: bool) -> None:
        """タブの言語に合う色付けと色見本を一度に反映する。"""
        highlighter = self.html_highlighter
        current = (highlighter.enabled, highlighter.javascript, highlighter.stylesheet, highlighter.inline_color_enabled, highlighter.json_mode)
        target = (mode in HTML_MODES, mode is EditMode.JAVASCRIPT, mode is EditMode.CSS,
                  show_swatches and (mode in HTML_MODES or mode is EditMode.CSS), mode in {EditMode.JSON, EditMode.JSONL})
        if current == target and self.syntax_mode is mode:
            return
        highlighter.enabled, highlighter.javascript, highlighter.stylesheet, highlighter.inline_color_enabled, highlighter.json_mode = target
        highlighter.markdown = mode is EditMode.MARKDOWN
        highlighter.jsonl_mode = mode is EditMode.JSONL
        self.syntax_mode = mode
        self._refresh_syntax_colors()
        self.viewport().update()

    def set_inline_color_preview(self, enabled: bool, *, stylesheet: bool) -> None:
        """設定変更とファイル形式の変更を表示に反映する。"""
        highlighter = self.html_highlighter
        if (highlighter.inline_color_enabled, highlighter.stylesheet) == (enabled, stylesheet):
            return
        highlighter.inline_color_enabled = enabled
        highlighter.stylesheet = stylesheet
        highlighter.rehighlight()
        self.viewport().update()

    def _visible_inline_colors(self, area: QRect) -> Iterator[tuple[QRect, int, str]]:
        """描画とクリックで同じ座標を使用する。"""
        block = self.firstVisibleBlock()
        offset = self.contentOffset()
        cursor = QTextCursor(self.document())
        viewport = self.viewport().rect()
        while block.isValid():
            bounds = self.blockBoundingGeometry(block).translated(offset)
            if bounds.top() > area.bottom():
                break
            data = block.userData()
            if block.isVisible() and bounds.bottom() >= area.top() and isinstance(data, InlineColorData):
                layout = block.layout()
                if layout is None:
                    block = block.next()
                    continue
                for relative, code in data.colors:
                    start = block.position() + relative
                    last_digit = relative + len(code) - 1
                    cursor.setPosition(block.position() + last_digit)
                    before = self.cursorRect(cursor)
                    if before.bottom() < area.top() or before.top() > area.bottom():
                        continue
                    line = layout.lineForTextPosition(last_digit)
                    if not line.isValid():
                        continue
                    # PySideのcursorToXは座標と補正済みカーソル位置を返す。
                    leading, _ = cast(tuple[float, int], line.cursorToX(last_digit, QTextLine.Edge.Leading))
                    trailing, _ = cast(tuple[float, int], line.cursorToX(last_digit, QTextLine.Edge.Trailing))
                    advance = round(trailing - leading)
                    if advance < HtmlSyntaxHighlighter.SWATCH_SPACE:
                        continue
                    size = min(12, max(0, before.height() - 2))
                    rect = QRect(before.left() + advance - size - 2, before.center().y() - size // 2, size, size)
                    if viewport.contains(rect) and area.intersects(rect):
                        yield rect, start, code
            block = block.next()

    def select_line_at_view_y(self, y_position: int) -> QTextCursor | None:
        """指定されたY座標にある行を選択するメソッド"""
        block: QTextBlock = self._visible_block_at_y(y_position)
        if not block.isValid():
            return None

        cursor = QTextCursor(block)
        cursor.setPosition(block.position() + block.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self.setFocus()
        return QTextCursor(block)

    def extend_line_selection(self, anchor: QTextCursor, y_position: int) -> None:
        """表示上の折り返しを含む論理行全体を、改行ごと選択する。"""
        if anchor.isNull() or anchor.document() != self.document():
            return
        viewport_height = self.viewport().height()
        if viewport_height <= 0:
            return
        scroll_bar = self.verticalScrollBar()
        if y_position < 0:
            scroll_bar.setValue(scroll_bar.value() - scroll_bar.singleStep())
        elif y_position >= viewport_height:
            scroll_bar.setValue(scroll_bar.value() + scroll_bar.singleStep())
        point = QPoint(0, min(max(0, y_position), viewport_height - 1))
        target = self.cursorForPosition(point).block()
        start_block = anchor.block()
        if not target.isValid() or not start_block.isValid():
            return
        if target == start_block:
            cursor = QTextCursor(start_block)
            cursor.setPosition(start_block.position() + start_block.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        else:
            first = start_block if start_block.blockNumber() < target.blockNumber() else target
            last = target if first == start_block else start_block
            end = last.next().position() if last.next().isValid() else self.document().characterCount() - 1
            cursor = QTextCursor(self.document())
            # Keep the moving end at the pointer, including when dragging upward.
            cursor.setPosition(first.position() if first == start_block else end)
            cursor.setPosition(end if first == start_block else first.position(), QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def _visible_block_at_y(self, y_position: int) -> QTextBlock:
        """指定されたY座標にある可視ブロックを取得するヘルパーメソッド"""
        block: QTextBlock = self.firstVisibleBlock()
        top: int = round(
            self.blockBoundingGeometry(block)
            .translated(self.contentOffset())
            .top()
        )
        bottom: int = top + round(self.blockBoundingRect(block).height())

        while block.isValid():
            if block.isVisible() and top <= y_position < bottom:
                return block
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
        return block

    def _paint_fixed_column_wrap_guide(self, event: QPaintEvent) -> None:
        """固定カラムラップのガイドラインを描画するヘルパーメソッド"""
        line_x = self.fixed_column_wrap_line_x()
        if line_x is None:
            return

        painter = QPainter(self.viewport())
        painter.setPen(QColor("#1f9d55"))
        painter.drawLine(line_x, event.rect().top(), line_x, event.rect().bottom())

    def set_search_matches(
        self,
        matches: list[SearchMatch],
        exclusion_matches: list[SearchMatch] | None = None,
        scope_bounds: tuple[int, int] | None = None,
        *,
        position_map: dict[int, int] | None = None,
    ) -> None:
        """検索マッチのリストを設定するメソッド"""
        self.search_matches = matches
        self.search_exclusion_matches = exclusion_matches or []
        self.search_scope_bounds = scope_bounds
        self.current_search_match_bounds = None
        self._search_position_map = position_map
        self._apply_extra_selections()
        self.search_marker_area.update()

    def clear_search_matches(self) -> None:
        """検索マッチをクリアするメソッド"""
        self.set_search_matches([], [], None)

    def mark_current_search_match(self) -> None:
        """今の検索結果を、置換対象のマーカー一覧とは別に表示する。"""
        cursor = self.textCursor()
        self.current_search_match_bounds = cursor.selectionStart(), cursor.selectionEnd()
        self._apply_extra_selections()
        self.search_marker_area.update()

    def _discard_departed_search_match(self) -> None:
        """カーソルまたは選択範囲が一致箇所から離れたらマーカーを消す。"""
        if self.current_search_match_bounds is None:
            return
        cursor = self.textCursor()
        if self.current_search_match_bounds != (cursor.selectionStart(), cursor.selectionEnd()):
            self._clear_current_search_match()

    def _clear_current_search_match(self) -> None:
        """今回の検索結果のマーカーを消し、表示を更新する。"""
        if self.current_search_match_bounds is not None:
            self.current_search_match_bounds = None
            self._apply_extra_selections()
            self.search_marker_area.update()

    def set_search_marker_colors(
        self,
        search_marker_color: str,
        current_match_marker_color: str,
    ) -> None:
        """検索マーカーの色を設定するメソッド"""
        self.search_marker_color: str = search_marker_color
        self.current_match_marker_color: str = current_match_marker_color
        self._apply_extra_selections()
        self.search_marker_area.update()

    def set_grammar_issue_lines(self, line_numbers: list[int]) -> None:
        """文法エラーの行番号リストを設定するメソッド"""
        self.grammar_issue_lines = sorted(
            {line_number for line_number in line_numbers if line_number > 0}
        )
        self._apply_extra_selections()

    def clear_grammar_issue_lines(self) -> None:
        """文法エラーの行番号リストをクリアするメソッド"""
        if not self.grammar_issue_lines:
            return
        self.grammar_issue_lines = []
        self._apply_extra_selections()

    def set_visible_whitespace_options(
        self,
        *,
        spaces_enabled: bool,
        tabs_enabled: bool,
        newlines_enabled: bool,
    ) -> None:
        """可視化する空白文字のオプションを設定するメソッド"""
        self.visible_spaces_enabled: bool = spaces_enabled
        self.visible_tabs_enabled: bool = tabs_enabled
        self.visible_newlines_enabled: bool = newlines_enabled
        self.viewport().update()

    def set_visible_whitespace_marker_colors(
        self,
        *,
        space_color: str,
        tab_color: str,
        newline_color: str,
    ) -> None:
        """可視化する空白文字のマーカー色を設定するメソッド"""
        self.visible_space_marker_color: str = space_color
        self.visible_tab_marker_color: str = tab_color
        self.visible_newline_marker_color: str = newline_color
        self.viewport().update()

    def visible_whitespace_marks(self) -> list[VisibleWhitespaceMark]:
        """可視化する空白文字の位置とマーカーを取得するメソッド"""
        source_text: str = self.toPlainText()
        marks: list[VisibleWhitespaceMark] = []
        for text_position, character in enumerate(source_text):
            marker = self._visible_whitespace_marker(character)
            if marker is not None:
                marks.append(VisibleWhitespaceMark(text_position, marker))
        return marks

    def _visible_whitespace_marker(self, character: str) -> str | None:
        """指定された文字に対応する可視化マーカーを取得するヘルパーメソッド"""
        if self.visible_spaces_enabled:
            if character == " ":
                return "·"
            if character == "\u3000":
                return "□"
        if self.visible_tabs_enabled and character == "\t":
            return "→"
        if self.visible_newlines_enabled and character == "\n":
            return "↵"
        return None

    def _paint_visible_whitespace(self, event: QPaintEvent) -> None:
        """可視化する空白文字を描画するヘルパーメソッド"""
        if not (
            self.visible_spaces_enabled
            or self.visible_tabs_enabled
            or self.visible_newlines_enabled
        ):
            return

        painter = QPainter(self.viewport())
        painter.setFont(self.font())

        block: QTextBlock = self.firstVisibleBlock()
        top: int = round(
            self.blockBoundingGeometry(block)
            .translated(self.contentOffset())
            .top()
        )
        bottom: int = top + round(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                self._paint_block_visible_whitespace(
                    painter,
                    event.rect(),
                    block,
                )

            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())

    def _paint_block_visible_whitespace(
        self,
        painter: QPainter,
        event_rect: QRect,
        block: QTextBlock,
    ) -> None:
        """指定されたブロック内の可視化する空白文字を描画するヘルパーメソッド"""
        cursor_position = block.position()
        for character in block.text():
            marker = self._visible_whitespace_marker(character)
            if marker is not None:
                self._paint_visible_whitespace_marker(
                    painter,
                    event_rect,
                    cursor_position,
                    marker,
                    character,
                )
            cursor_position += 2 if ord(character) > 0xFFFF else 1

        if block.next().isValid():
            marker = self._visible_whitespace_marker("\n")
            if marker is not None:
                self._paint_visible_whitespace_marker(
                    painter,
                    event_rect,
                    cursor_position,
                    marker,
                    "\n",
                )

    def _paint_visible_whitespace_marker(
        self,
        painter: QPainter,
        event_rect: QRect,
        cursor_position: int,
        marker: str,
        character: str,
    ) -> None:
        """指定された位置に可視化する空白文字のマーカーを描画するヘルパーメソッド"""
        cursor = QTextCursor(self.document())
        cursor.setPosition(cursor_position)
        marker_rect: QRect = self.cursorRect(cursor)

        if not marker_rect.intersects(
            event_rect.adjusted(-20, -20, 20, 20)
            ):
            return

        painter.setFont(self.font())
        painter.setPen(
            QColor(
                self._visible_whitespace_marker_color(character)
                )
            )

        if character != "\n":
            next_cursor = QTextCursor(self.document())
            next_cursor.setPosition(cursor_position + 1)
            next_rect: QRect = self.cursorRect(next_cursor)

            # 同じ表示行なら、現在位置～次文字位置を
            # 実際の1文字分の描画領域として使用する。
            if next_rect.top() == marker_rect.top():
                width: int = next_rect.left() - marker_rect.left()

                if width > 0:
                    marker_rect.setWidth(width)

        if character == "\n":
            marker_rect.translate(2, 0)
            marker_rect.setWidth(
                max(
                    marker_rect.width(),
                    self.fontMetrics().height(),
                )
            )
            alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        elif character == "\t":
            # 上で取得できなかった場合だけfallback
            if marker_rect.width() <= 1:
                marker_rect.setWidth(round(self.tabStopDistance()))

            alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        else:
            # 半角・全角スペース
            if marker_rect.width() <= 1:
                marker_rect.setWidth(
                    max(
                        1,
                        self.fontMetrics().horizontalAdvance(character),
                    )
                )

            alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter

        painter.drawText(marker_rect, alignment, marker)

    def _visible_whitespace_marker_color(self, character: str) -> str:
        """指定された文字に対応する可視化マーカーの色を取得するヘルパーメソッド"""
        if character == "\t":
            return self.visible_tab_marker_color
        if character == "\n":
            return self.visible_newline_marker_color
        return self.visible_space_marker_color

    def _apply_search_highlights(self) -> None:
        """検索マッチのハイライトを適用するヘルパーメソッド"""
        if not self.search_matches:
            return
        cursor = self.textCursor()
        bounds = (
            (cursor.selectionStart(), cursor.selectionEnd())
            if cursor.hasSelection()
            else None
        )
        if bounds != self._highlight_selection_bounds:
            self._apply_extra_selections()

    def _apply_extra_selections(self) -> None:
        """文法エラーと検索マッチのハイライトを適用するヘルパーメソッド"""
        cursor = self.textCursor()
        self._highlight_selection_bounds = (
            (cursor.selectionStart(), cursor.selectionEnd())
            if cursor.hasSelection()
            else None
        )
        selections: list[QTextEdit.ExtraSelection] = []
        for marker_cursor, color in self.script_markers.ranges:
            marker = QTextEdit.ExtraSelection()
            marker.cursor = marker_cursor
            marker.format.setBackground(QColor(COLORS[color]))
            selections.append(marker)
        selections.extend(self._grammar_issue_selections())
        position_map = self._search_cursor_positions()
        scope_selection = self._search_scope_selection(position_map)
        if scope_selection is not None:
            selections.append(scope_selection)
        selections.extend(self._search_match_selections(position_map))
        if (
            self.current_search_match_bounds is not None
            and self.current_search_match_bounds[1] < self.document().characterCount()
        ):
            start, end = self.current_search_match_bounds
            current = QTextEdit.ExtraSelection()
            current.cursor = QTextCursor(self.document())
            current.cursor.setPosition(start)
            current.cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            current.format.setBackground(QColor(self.current_match_marker_color))
            if start == end:
                current.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selections.append(current)
        self.setExtraSelections(selections)

    def _search_cursor_positions(self) -> dict[int, int]:
        """文書を1回たどって、マーカーの位置をQtのUTF-16位置に変換する。"""
        if self._search_position_map is not None:
            return self._search_position_map
        positions: set[int] = set()
        if self.search_scope_bounds is not None:
            positions.update(self.search_scope_bounds)
        for match in (*self.search_matches[:1000], *self.search_exclusion_matches[:1000]):
            positions.update((match.start, match.end))
        if not positions:
            return {}
        source_text = self.toPlainText()
        position_map: dict[int, int] = {}
        previous_text_position = 0
        cursor_position = 0
        for text_position in sorted(positions):
            bounded_position = min(max(text_position, 0), len(source_text))
            cursor_position += len(
                source_text[previous_text_position:bounded_position].encode("utf-16-le")
            ) // 2
            position_map[text_position] = cursor_position
            previous_text_position = bounded_position
        return position_map

    def _search_scope_selection(
        self, position_map: dict[int, int]
    ) -> QTextEdit.ExtraSelection | None:
        """範囲限定検索で保持している選択範囲を表示するハイライトを作る。"""
        if self.search_scope_bounds is None:
            return None
        scope_start, scope_end = self.search_scope_bounds
        if scope_start >= scope_end:
            return None

        scope_format = QTextCharFormat()
        scope_format.setBackground(QColor(self.search_scope_marker_color))
        scope_cursor = QTextCursor(self.document())
        scope_cursor.setPosition(position_map[scope_start])
        scope_cursor.setPosition(
            position_map[scope_end],
            QTextCursor.MoveMode.KeepAnchor,
        )
        selection = QTextEdit.ExtraSelection()
        selection.format = scope_format
        selection.cursor = scope_cursor
        return selection

    def _grammar_issue_selections(self) -> list[QTextEdit.ExtraSelection]:
        """文法エラーの行に対するハイライトを適用するヘルパーメソッド"""
        issue_format = QTextCharFormat()
        issue_format.setBackground(QColor(self.grammar_issue_background_color))
        issue_format.setProperty(QTextFormat.Property.FullWidthSelection, True)

        selections: list[QTextEdit.ExtraSelection] = []
        for line_number in self.grammar_issue_lines:
            block: QTextBlock = self.document().findBlockByNumber(line_number - 1)
            if not block.isValid():
                continue
            cursor: QTextCursor = QTextCursor(block)
            selection: QTextEdit.ExtraSelection = QTextEdit.ExtraSelection()
            selection.format = issue_format
            selection.cursor = cursor
            selections.append(selection)
        return selections

    def _search_match_selections(
        self, position_map: dict[int, int]
    ) -> list[QTextEdit.ExtraSelection]:
        """検索マッチに対するハイライトを適用するヘルパーメソッド"""
        highlight_format: QTextCharFormat = QTextCharFormat()
        highlight_format.setBackground(QColor(self.search_marker_color))
        current_highlight_format: QTextCharFormat = QTextCharFormat()
        current_highlight_format.setBackground(QColor(self.current_match_marker_color))
        exclusion_highlight_format: QTextCharFormat = QTextCharFormat()
        exclusion_highlight_format.setBackground(QColor(self.current_match_marker_color))

        selections: list[QTextEdit.ExtraSelection] = []
        cursor: QTextCursor = self.textCursor()
        selection_start = cursor.selectionStart()
        selection_end = cursor.selectionEnd()
        for match in self.search_matches[:1000]:
            if match.start == match.end:
                continue
            selection: QTextEdit.ExtraSelection = QTextEdit.ExtraSelection()
            selection.format = (
                current_highlight_format
                if position_map[match.start] == selection_start
                and position_map[match.end] == selection_end
                else highlight_format
            )
            match_cursor: QTextCursor = QTextCursor(self.document())
            match_cursor.setPosition(position_map[match.start])
            match_cursor.setPosition(
                position_map[match.end],
                QTextCursor.MoveMode.KeepAnchor,
            )
            selection.cursor = match_cursor
            selections.append(selection)
        for match in self.search_exclusion_matches[:1000]:
            if match.start == match.end:
                continue
            selection: QTextEdit.ExtraSelection = QTextEdit.ExtraSelection()
            selection.format = exclusion_highlight_format
            match_cursor: QTextCursor = QTextCursor(self.document())
            match_cursor.setPosition(position_map[match.start])
            match_cursor.setPosition(
                position_map[match.end],
                QTextCursor.MoveMode.KeepAnchor,
            )
            selection.cursor = match_cursor
            selections.append(selection)
        return selections

    def text_position_to_cursor_position(self, text_position: int) -> int:
        """テキスト位置をカーソル位置に変換するメソッド"""
        source_text: str = self.toPlainText()
        bounded_position: int = min(max(text_position, 0), len(source_text))
        return len(source_text[:bounded_position].encode("utf-16-le")) // 2

    def cursor_position_to_text_position(self, cursor_position: int) -> int:
        """カーソル位置をテキスト位置に変換するメソッド"""
        source_text: str = self.toPlainText()
        bounded_position: int = max(cursor_position, 0)
        utf16_position: int = 0
        for text_position, character in enumerate(source_text):
            character_width = 2 if ord(character) > 0xFFFF else 1
            if utf16_position + character_width > bounded_position:
                return text_position
            utf16_position += character_width
        return len(source_text)

    def paint_line_number_area(self, event: QPaintEvent) -> None:
        """行番号エリアを描画するメソッド"""
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor("#f3f3f3"))

        block: QTextBlock = self.firstVisibleBlock()
        block_number: int = block.blockNumber()
        top: int = round(
            self.blockBoundingGeometry(block)
            .translated(self.contentOffset())
            .top()
        )
        bottom: int = top + round(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number: str = str(block_number + 1)
                painter.setPen(QColor("#606060"))
                painter.drawText(
                    0,
                    top,
                    self.line_number_area.width() - 5,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    number,
                )

            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def paint_search_marker_area(self, event: QPaintEvent) -> None:
        """検索マーカーエリアを描画するメソッド"""
        painter = QPainter(self.search_marker_area)
        painter.fillRect(event.rect(), QColor("#f7f7f7"))
        if not self.search_matches and self.current_search_match_bounds is None:
            return

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.search_marker_color))
        area_width: int = self.search_marker_area.width()
        area_height: int = max(1, self.search_marker_area.height())
        block_count: int = max(1, self.blockCount())
        position_map = self._search_cursor_positions()
        marked_lines: set[int] = {
            self.document().findBlock(position_map[match.start]).blockNumber()
            for match in self.search_matches
            if match.start != match.end
        }
        for line_number in marked_lines:
            marker_y: int = round((line_number / block_count) * area_height)
            painter.drawRect(2, marker_y, area_width - 4, 3)
        if self.current_search_match_bounds is not None:
            line_number = self.document().findBlock(self.current_search_match_bounds[0]).blockNumber()
            marker_y = min(max(0, area_height - 3), round((line_number / block_count) * area_height))
            painter.setBrush(QColor(self.current_match_marker_color))
            painter.drawRect(2, marker_y, area_width - 4, 3)


def _valid_color_or_default(color_code: str, default: str) -> str:
    """指定された色コードが有効かどうかを確認し、有効であればその色コードを返し、無効であればデフォルトの色コードを返すヘルパーメソッド"""
    color = QColor(color_code)
    if color.isValid():
        return color.name()
    return default
