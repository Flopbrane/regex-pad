"""Display the current Markdown text in a separate, manually refreshed window."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


class MarkdownViewerDialog(QDialog):
    """Read-only Markdown preview; no background rendering or browser service."""

    def __init__(self, refresh_label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.resize(900, 680)
        self.browser = QTextBrowser(self)
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.refresh_button = QPushButton(refresh_label, self)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.refresh_button)
        layout = QVBoxLayout(self)
        layout.addLayout(buttons)
        layout.addWidget(self.browser)

    def render(self, source: str, load_file_path: Path | None = None) -> None:
        """Show a snapshot of the editor; resolve relative images beside saved files."""
        base = QUrl.fromLocalFile(str(load_file_path.parent.resolve()) + "/") if load_file_path else QUrl()
        self.browser.document().setBaseUrl(base)
        self.browser.document().setMarkdown(source, QTextDocument.MarkdownFeature.MarkdownDialectGitHub)
        self.browser.verticalScrollBar().setValue(0)
