# pylint: disable=E0611,C0301
"""生成前に掲載見出しとHTMLを確認する目次ダイアログ。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from editor.edit_mode import EditMode
from editor.heading_outline import Heading, HierarchyMode
from editor.toc_builder import TocError, TocPlan, build_toc_plan


class TocDialog(QDialog):
    """目次に含める見出しを選択して変更内容を確認する。"""

    def __init__(
        self, source: str, headings: list[Heading], mode: EditMode,
        hierarchy: HierarchyMode, text: Callable[[str], str], parent: QWidget,
        insertion_position: int | None = None,
    ) -> None:
        super().__init__(parent)
        self.source: str = source
        self.insertion_position = insertion_position
        self.headings: tuple[Heading, ...] = tuple(headings)
        self.mode: EditMode = mode
        self.hierarchy: HierarchyMode = hierarchy
        self.plan: TocPlan | None = None
        self.setWindowTitle(text("toc.title"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text("toc.hierarchy"), self))
        self.hierarchy_choice = QComboBox(self)
        for key in ("auto", "level", "number"):
            self.hierarchy_choice.addItem(text(f"heading_outline.{key}"), key)
        self.hierarchy_choice.setCurrentIndex(self.hierarchy_choice.findData(hierarchy))
        self.hierarchy_choice.currentIndexChanged.connect(self.update_preview)
        layout.addWidget(self.hierarchy_choice)
        layout.addWidget(QLabel(text("toc.select"), self))
        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        for heading in self.headings:
            item = QTreeWidgetItem(self.tree, [f"H{heading.level} · {heading.title}"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Unchecked if heading.level == 1 else Qt.CheckState.Checked)
        layout.addWidget(self.tree)
        layout.addWidget(QLabel(text("toc.preview"), self))
        self.preview = QTextEdit(self)
        self.preview.setReadOnly(True)
        self.preview.setAcceptRichText(False)
        layout.addWidget(self.preview)
        self.error = QLabel(self)
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, parent=self,
        )
        self.apply_button: QPushButton = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText(text("toc.apply"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(text("toc.cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.tree.itemChanged.connect(self.update_preview)
        self.resize(650, 560)
        self.update_preview()

    def update_preview(self, _item: QTreeWidgetItem | None = None, _column: int = 0) -> None:
        """チェックのたびに元データから安全な生成計画を作り直す。"""
        selected: list[int] = []
        for index in range(self.tree.topLevelItemCount()):
            item: QTreeWidgetItem | None = self.tree.topLevelItem(index)
            if item is not None and item.checkState(0) == Qt.CheckState.Checked:
                selected.append(index)
        try:
            self.plan = build_toc_plan(
                self.source, self.headings, selected, self.mode, self.hierarchy_choice.currentData(),
                self.insertion_position,
            )
        except TocError as error:
            self.plan = None
            self.preview.clear()
            self.error.setText(str(error))
            self.apply_button.setEnabled(False)
            return
        mapping = "\n".join(f"{title} → #{anchor}" for title, anchor in self.plan.anchors)
        self.preview.setPlainText(self.plan.preview + "\n\n" + mapping)
        self.error.clear()
        self.apply_button.setEnabled(True)
