"""Extensible language-specific coloring choices for the Options dialog."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QWidget

from editor.syntax_colors import (
    SYNTAX_LANGUAGES,
    SYNTAX_PROFILES,
    normalize_syntax_profiles,
)
from localization.translator import Translator


class SyntaxColorsWidget(QWidget):
    """Keep each language's selection independent, including unknown future IDs."""

    def __init__(self, translator: Translator, parent: QWidget) -> None:
        super().__init__(parent)
        self.translator = translator
        self._profiles: dict[str, str] = {}
        layout = QFormLayout(self)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addRow(self.hint)
        self.combos: dict[str, QComboBox] = {}
        for language in SYNTAX_LANGUAGES:
            combo = QComboBox()
            for profile in SYNTAX_PROFILES:
                combo.addItem("", profile)
            self.combos[language] = combo
            layout.addRow("JSON / JSONL" if language == "json" else "JavaScript", combo)
        self.apply_language()

    def apply_language(self) -> None:
        self.hint.setText(self.translator.text("syntax.hint"))
        for combo in self.combos.values():
            for index, profile in enumerate(SYNTAX_PROFILES):
                combo.setItemText(index, self.translator.text("syntax." + profile))

    def set_profiles(self, profiles: dict[str, str]) -> None:
        self._profiles = normalize_syntax_profiles(profiles)
        for language, combo in self.combos.items():
            combo.setCurrentIndex(combo.findData(self._profiles.get(language, "standard")))

    def profiles(self) -> dict[str, str]:
        result = dict(self._profiles)
        for language, combo in self.combos.items():
            profile = str(combo.currentData())
            if profile == "standard":
                result.pop(language, None)
            else:
                result[language] = profile
        return result
