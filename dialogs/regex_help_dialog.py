"""正規表現の説明と作例を表示する画面を提供する。"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from localization.translator import Translator

SEARCH_COLUMN = 2
MIN_COLUMN_WIDTHS = (140, 180, 220, 170, 190, 150, 190, 380, 200, 260)
HEADERS = {
    "EN_Ver.": ["Section", "Topic", "Search pattern", "Replacement text", "Input example", "Matched text", "Result", "Explanation"],
    "JP_Ver.": ["区分", "項目", "検索文字列", "置換文字列", "入力例", "一致部分", "置換結果", "説明"],
}
NOTES = {
    "EN_Ver.": (
        "Turn on Regular Expression in Find/Replace to use these patterns and "
        "replacement references. \\d searches for a digit; \\1 or \\g<1> reuses "
        "a captured group in the replacement field. Double-click a row to "
        "insert its search pattern."
    ),
    "JP_Ver.": (
        "検索/置換画面で「正規表現として検索する」を有効にしてください。"
        "\\d は数字を探す検索記法、\\1・\\g<1> は括弧で保存した文字列を"
        "置換欄で再利用する記法です。行をダブルクリックすると検索文字列を挿入します。"
    ),
}
COLUMNS = ("section", "topic", "search", "replacement", "input", "match", "result", "explanation", "exclusion", "options")
HEADERS['EN_Ver.'] += ['Exclusion pattern', 'Required settings']
HEADERS['JP_Ver.'] += ['除外文字列', '必要な設定']
NOTES['EN_Ver.'] = (
    r'Search syntax and replacement syntax differ: \d finds digits; \1 needs a capturing (...) group; '
    r'\g<0> reuses the entire match. /1 is literal text. Results below use Replace All on the input example. '
    'Check Required settings for each row. Exclusion protects overlapping matches. Whole word uses Unicode '
    'word boundaries, not Japanese word segmentation. Selected/visible-only limits apply to the current search scope. '
    'Double-click inserts only the search pattern; Copy buttons copy the other fields without changing the document.'
)
NOTES['JP_Ver.'] = (
    r'検索欄と置換欄では書き方が異なります。\d は数字を検索、\1 は検索側の (...) が必要、'
    r'\g<0> は一致全体を再利用します。/1 は文字どおりです。結果は入力例に「すべて置換」したものです。'
    'バックスラッシュはフォントにより円記号の形で表示されます。'
    '行ごとの「必要な設定」を確認してください。除外範囲と重なる一致は対象外です。'
    '「単語全体に一致」はUnicodeの単語境界で判定し、日本語の形態素解析ではありません。'
    '選択範囲内・表示範囲内の設定は現在の検索範囲を制限します。'
    'ダブルクリックは検索式だけを挿入します。コピーボタンは本文を変更しません。'
)
LABELS = {
    'EN_Ver.': ('All sections', 'Section', 'Copy replacement', 'Copy exclusion',
                '(empty: delete match)', '(unused: Unicode normalization)', '(none)', '(empty text)',
                'Regex', 'Case sensitive', 'Whole word', 'Unicode normalization'),
    'JP_Ver.': ('すべての区分', '区分', '置換文字列をコピー', '除外文字列をコピー',
                '（空欄：一致部分を削除）', '（使用しない：Unicode正規化）', '（なし）', '（空文字列）',
                '正規表現', '大文字小文字を区別', '単語全体に一致', 'Unicode正規化'),
}


class RegexHelpDialog(QDialog):
    """正規表現の構文と作例を表示する画面。"""
    pattern_insert_requested = Signal(str)

    def __init__(
        self,
        regex_help_path: Path | dict[str, Path],
        translator: Translator,
        parent: QWidget | None = None,
    ) -> None:
        """使用言語とヘルプの表示部品を初期化する。"""
        super().__init__(parent)
        self.translator = translator
        self.resize(1100, 620)
        self.regex_help_paths = (
            {"EN_Ver.": regex_help_path}
            if isinstance(regex_help_path, Path)
            else regex_help_path
        )
        self.language_combo_box = QComboBox(self)
        for language_name in self.regex_help_paths:
            self.language_combo_box.addItem(language_name)

        self.table = QTableWidget(self)
        self.table.setColumnCount(len(COLUMNS))
        header = self.table.horizontalHeader()
        header.setSectionsMovable(True)
        for column, width in enumerate(MIN_COLUMN_WIDTHS):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(column, width)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.section_combo_box = QComboBox(self)
        self.section_label = QLabel(self)
        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(210)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.insert_button = button_box.addButton(
            self.translator.text("regex_help.insert"),
            QDialogButtonBox.ButtonRole.ActionRole,
        )
        self.copy_replacement_button = button_box.addButton('', QDialogButtonBox.ButtonRole.ActionRole)
        self.copy_exclusion_button = button_box.addButton('', QDialogButtonBox.ButtonRole.ActionRole)
        self.language_label = QLabel(self)
        self.instructions_label = QLabel(self)
        self.instructions_label.setWordWrap(True)
        language_layout = QHBoxLayout()
        language_layout.addWidget(self.language_label)
        language_layout.addWidget(self.language_combo_box)
        language_layout.addWidget(self.section_label)
        language_layout.addWidget(self.section_combo_box)
        language_layout.addStretch()
        layout = QVBoxLayout()
        layout.addLayout(language_layout)
        layout.addWidget(self.instructions_label)
        layout.addWidget(self.table)
        layout.addWidget(self.details)
        layout.addWidget(button_box)
        self.setLayout(layout)

        self._load_current_language()
        self.insert_button.clicked.connect(self._emit_selected_pattern)
        button_box.rejected.connect(self.close)
        self.table.itemDoubleClicked.connect(self._emit_item_pattern)
        self.language_combo_box.currentTextChanged.connect(self._load_current_language)
        self.section_combo_box.currentIndexChanged.connect(self._filter_rows)
        self.table.itemSelectionChanged.connect(self._update_details)
        self.copy_replacement_button.clicked.connect(lambda: self._copy_field('replacement'))
        self.copy_exclusion_button.clicked.connect(lambda: self._copy_field('exclusion'))
        self.apply_language()

    def apply_language(self) -> None:
        """言語を切り替え、説明と見出しを更新する。"""
        self.setWindowTitle(self.translator.text("regex_help.title"))
        self.language_label.setText(self.translator.text("regex_help.language"))
        self.insert_button.setText(self.translator.text("regex_help.insert"))
        self._set_headers()

    def _set_headers(self) -> None:
        """説明表の列見出しを設定する。"""
        language = self.language_combo_box.currentText()
        self.table.setHorizontalHeaderLabels(HEADERS.get(language, HEADERS["EN_Ver."]))
        self.instructions_label.setText(NOTES.get(language, NOTES["EN_Ver."]))
        labels = LABELS.get(language, LABELS['EN_Ver.'])
        self.section_label.setText(labels[1])
        self.copy_replacement_button.setText(labels[2])
        self.copy_exclusion_button.setText(labels[3])

    def _load_current_language(self) -> None:
        """現在の言語の正規表現ヘルプを読み込む。"""
        self._set_headers()
        load_file_path = self.regex_help_paths[self.language_combo_box.currentText()]
        load_data = json.loads(load_file_path.read_text(encoding="utf-8"))
        self._entries = load_data
        labels = LABELS.get(self.language_combo_box.currentText(), LABELS['EN_Ver.'])
        self.section_combo_box.blockSignals(True)
        self.section_combo_box.clear()
        self.section_combo_box.addItem(labels[0], '')
        for section in dict.fromkeys(item['section'] for item in load_data):
            self.section_combo_box.addItem(section, section)
        self.section_combo_box.blockSignals(False)
        self.table.setRowCount(len(load_data))
        for row, item in enumerate(load_data):
            for column, key in enumerate(COLUMNS):
                value = self._display_value(item, key)
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.table.setItem(row, column, cell)
        self.table.resizeColumnsToContents()
        for column, minimum_width in enumerate(MIN_COLUMN_WIDTHS):
            self.table.setColumnWidth(
                column, min(max(self.table.columnWidth(column), minimum_width), max(minimum_width, 480))
            )
        self.table.resizeRowsToContents()
        self._filter_rows()

    def _display_value(self, entry: dict, key: str) -> str:
        labels = LABELS.get(self.language_combo_box.currentText(), LABELS['EN_Ver.'])
        if key == 'options':
            options = entry.get('options', {'regular_expression': True})
            return ' / '.join(
                f'{label}: {"ON" if options.get(name, False) else "OFF"}'
                for label, name in zip(labels[8:], ('regular_expression', 'case_sensitive', 'whole_word', 'unicode_normalize'), strict=True)
            )
        value = str(entry.get(key, ''))
        if value:
            return value
        if key == 'replacement':
            return labels[5] if entry['mode'] == 'normalization' else labels[4]
        return labels[6] if key == 'exclusion' else labels[7]

    def _filter_rows(self) -> None:
        section = self.section_combo_box.currentData()
        first_visible = -1
        for row, entry in enumerate(self._entries):
            hidden = bool(section and entry['section'] != section)
            self.table.setRowHidden(row, hidden)
            if not hidden and first_visible < 0:
                first_visible = row
        if first_visible >= 0:
            self.table.selectRow(first_visible)
        self._update_details()

    def _update_details(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._entries):
            self.details.clear()
            return
        headers = HEADERS.get(self.language_combo_box.currentText(), HEADERS['EN_Ver.'])
        order = ('topic', 'search', 'replacement', 'exclusion', 'options', 'input', 'result', 'match', 'explanation')
        self.details.setPlainText('\n'.join(
            f'{headers[COLUMNS.index(key)]}: {self._display_value(self._entries[row], key)}'
            for key in order
        ))
        self.copy_replacement_button.setEnabled(self._entries[row]['mode'] != 'normalization')

    def _copy_field(self, key: str) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._entries):
            QGuiApplication.clipboard().setText(str(self._entries[row].get(key, '')))

    def _emit_selected_pattern(self) -> None:
        """現在の行にある挿入用パターンを通知する。"""
        selected_items = self.table.selectedItems()
        if selected_items:
            self._emit_item_pattern(selected_items[0])

    def _emit_item_pattern(self, item: QTableWidgetItem) -> None:
        """指定行のパターンの挿入を通知する。"""
        pattern_item = self.table.item(item.row(), SEARCH_COLUMN)
        if pattern_item is not None:
            self.pattern_insert_requested.emit(pattern_item.text())
