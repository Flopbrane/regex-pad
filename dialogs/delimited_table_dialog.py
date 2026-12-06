"""Preview delimited data as Markdown before replacing the editor selection."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from editor.delimited_table import (
    DelimitedTableError,
    delimited_to_markdown,
    suggest_delimiter,
)
from localization.translator import Translator


class DelimitedTableDialog(QDialog):
    """Use event-driven option changes; keep the source selection immutable."""

    def __init__(
        self, source: str, translator: Translator, parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.source = source
        self.translator = translator
        self.markdown_text = ""
        self.setWindowTitle(translator.text("action.delimited_table"))
        self.resize(900, 720)
        self.format_combo = QComboBox(self)
        modes = ("csv", "tsv", "semicolon", "ssv", "spaces")
        for mode in modes:
            self.format_combo.addItem(translator.text(f"delimited_table.{mode}"), mode)
        self.format_combo.setCurrentIndex(modes.index(suggest_delimiter(source)))
        self.header_check = QCheckBox(translator.text("delimited_table.header"), self)
        self.header_check.setChecked(True)
        self.merge_check = QCheckBox(translator.text("delimited_table.merge"), self)
        self.message_label = QLabel(self)
        self.message_label.setWordWrap(True)
        self.markdown_preview = QPlainTextEdit(self)
        self.markdown_preview.setReadOnly(True)
        self.table_preview = QTextBrowser(self)
        self.table_preview.setOpenLinks(False)
        self.table_preview.setOpenExternalLinks(False)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self,
        )
        self.apply_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert isinstance(self.apply_button, QPushButton)
        self.apply_button.setText(translator.text("delimited_table.apply"))
        cancel_button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        assert isinstance(cancel_button, QPushButton)
        cancel_button.setText(translator.text("delimited_table.cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        options = QHBoxLayout()
        options.addWidget(QLabel(translator.text("delimited_table.format"), self))
        options.addWidget(self.format_combo)
        options.addWidget(self.header_check)
        layout = QVBoxLayout(self)
        layout.addLayout(options)
        layout.addWidget(self.merge_check)
        hint = QLabel(translator.text("delimited_table.hint"), self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(self.message_label)
        layout.addWidget(QLabel(translator.text("delimited_table.rendered"), self))
        layout.addWidget(self.table_preview)
        layout.addWidget(QLabel("Markdown", self))
        layout.addWidget(self.markdown_preview)
        layout.addWidget(self.buttons)
        self.format_combo.currentIndexChanged.connect(self.update_preview)
        self.header_check.toggled.connect(self.update_preview)
        self.merge_check.toggled.connect(self.update_preview)
        self.update_preview()

    def update_preview(self) -> None:
        """Invalidate the previous result on errors so Apply cannot use stale text."""
        self.markdown_text = ""
        self.merge_check.setEnabled(self.format_combo.currentData() in {"ssv", "spaces"})
        try:
            self.markdown_text = delimited_to_markdown(
                self.source, self.format_combo.currentData(),
                first_row_header=self.header_check.isChecked(),
                merge_last=self.merge_check.isEnabled() and self.merge_check.isChecked(),
                column_label=self.translator.text("delimited_table.column"),
            )
        except DelimitedTableError as error:
            self.message_label.setText(self.translator.text(error.key, **error.values))
        else:
            self.message_label.setText(self.translator.text("delimited_table.ready"))
        self.markdown_preview.setPlainText(self.markdown_text)
        self.table_preview.setMarkdown(self.markdown_text)
        self.apply_button.setEnabled(bool(self.markdown_text))

    def accept(self) -> None:
        """Guard keyboard acceptance as well as the disabled Apply button."""
        if self.markdown_text:
            super().accept()
