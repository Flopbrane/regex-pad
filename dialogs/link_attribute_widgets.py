"""Beginner-oriented target and rel controls, preserving existing values."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

TARGET_VALUES = ("", "_self", "_blank", "_parent", "_top")
REL_VALUES = ("noopener", "noreferrer", "nofollow", "ugc", "sponsored", "external")


class TargetEditor(QWidget):
    textChanged = Signal(str)

    def __init__(self, text: Callable[[str], str], parent: QWidget) -> None:
        super().__init__(parent)
        self.translate = text
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox(self)
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.combo.setAccessibleName(text("links.target"))
        self.combo.setToolTip(text("links.help.target"))
        for value in TARGET_VALUES:
            key = "default" if not value else value[1:]
            self.combo.addItem(text("links.target_option." + key), value)
            self.combo.setItemData(self.combo.count() - 1, text("links.target_help." + key),
                                   Qt.ItemDataRole.ToolTipRole)
        self.description = QLabel(self)
        self.description.setWordWrap(True)
        layout.addWidget(self.combo)
        layout.addWidget(self.description)
        self.combo.editTextChanged.connect(self._changed)
        self._update_description()

    def text(self) -> str:
        index = self.combo.currentIndex()
        if index >= 0 and self.combo.currentText() == self.combo.itemText(index):
            return str(self.combo.itemData(index))
        return self.combo.currentText()

    def setText(self, value: str) -> None:
        index = self.combo.findData(value)
        self.combo.setCurrentIndex(index)
        if index < 0:
            self.combo.setEditText(value)
        self._update_description()

    def _update_description(self) -> None:
        value = self.text().lower()
        key = ("default" if not value else value[1:]) if value in TARGET_VALUES else "custom"
        self.description.setText(self.translate("links.target_help." + key))

    def _changed(self) -> None:
        self._update_description()
        self.textChanged.emit(self.text())


class RelEditor(QWidget):
    textChanged = Signal(str)

    def __init__(self, text: Callable[[str], str], parent: QWidget) -> None:
        super().__init__(parent)
        self.translate = text
        self._original = ""
        self._original_keys: set[str] = set()
        self._loading = False
        self.checkboxes: dict[str, QCheckBox] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        hint = QLabel(text("links.help.rel"), self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.grid = QGridLayout()
        layout.addLayout(self.grid)
        for value in REL_VALUES:
            self._add_checkbox(value)

    def _add_checkbox(self, value: str) -> QCheckBox:
        key = value.lower()
        if key in REL_VALUES:
            label = self.translate("links.rel_option." + key)
            help_text = self.translate("links.rel_help." + key)
        else:
            label = value.replace("&", "&&") + " — " + self.translate("links.rel_custom")
            help_text = self.translate("links.rel_help.custom")
        checkbox = QCheckBox(label, self)
        checkbox.setAccessibleName("rel: " + value)
        checkbox.setToolTip(help_text)
        index = len(self.checkboxes)
        self.grid.addWidget(checkbox, index // 2, index % 2)
        self.checkboxes[key] = checkbox
        checkbox.toggled.connect(self._changed)
        return checkbox

    def setText(self, value: str) -> None:
        before = self.text()
        self._loading = True
        try:
            for key in list(self.checkboxes):
                if key not in REL_VALUES:
                    checkbox = self.checkboxes.pop(key)
                    self.grid.removeWidget(checkbox)
                    checkbox.hide()
                    checkbox.deleteLater()
            self._original = value
            self._original_keys = {token.lower() for token in value.split()}
            for token in value.split():
                if token.lower() not in self.checkboxes:
                    self._add_checkbox(token)
            for key, checkbox in self.checkboxes.items():
                checkbox.setChecked(key in self._original_keys)
        finally:
            self._loading = False
        if before != self.text():
            self.textChanged.emit(self.text())

    def text(self) -> str:
        checked = {key for key, checkbox in self.checkboxes.items() if checkbox.isChecked()}
        if checked == self._original_keys:
            return self._original
        tokens = [token for token in self._original.split() if token.lower() in checked]
        tokens.extend(key for key in self.checkboxes if key in checked and key not in self._original_keys)
        return " ".join(tokens)

    def _changed(self) -> None:
        if not self._loading:
            self.textChanged.emit(self.text())
