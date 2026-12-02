# pylint: disable=E0611,C0301
"""生成前に掲載見出しとHTMLを確認する目次ダイアログ。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from editor.edit_mode import EditMode
from editor.heading_outline import Heading, HierarchyMode, heading_depth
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
        self.text = text
        self.plan: TocPlan | None = None
        self.setWindowTitle(text("toc.title"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text("toc.hierarchy"), self))
        self.hierarchy_choice = QComboBox(self)
        for key in ("auto", "level", "number"):
            self.hierarchy_choice.addItem(text(f"heading_outline.{key}"), key)
        self.hierarchy_choice.addItem(text("toc.manual"), "manual")
        self.hierarchy_choice.setCurrentIndex(self.hierarchy_choice.findData(hierarchy))
        self.hierarchy_choice.currentIndexChanged.connect(self._hierarchy_changed)
        layout.addWidget(self.hierarchy_choice)
        layout.addWidget(QLabel(text("toc.id_mode"), self))
        self.id_choice = QComboBox(self)
        self.id_choice.addItem(text("toc.id_sequential"), "sequential")
        self.id_choice.addItem(text("toc.id_heading"), "heading")
        self.id_choice.currentIndexChanged.connect(self.update_preview)
        layout.addWidget(self.id_choice)
        layout.addWidget(QLabel(text("toc.colors"), self))
        color_row = QHBoxLayout()
        self.colors: dict[str, str] = {}
        self.color_buttons: dict[str, QPushButton] = {}
        for key in ("background", "text", "link"):
            button = QPushButton(f'{text("toc.color_" + key)}: {text("toc.unset")}', self)
            button.clicked.connect(lambda checked=False, target=key: self._choose_color(target))
            self.color_buttons[key] = button
            color_row.addWidget(button)
        reset_colors = QPushButton(text("toc.reset_colors"), self)
        reset_colors.clicked.connect(self._reset_colors)
        color_row.addWidget(reset_colors)
        layout.addLayout(color_row)
        layout.addWidget(QLabel(text("toc.select"), self))
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels([text("toc.heading_column"), text("toc.depth_column")])
        self.depth_inputs: list[QSpinBox] = []
        base_level = min((heading.level for heading in self.headings), default=1)
        for heading in self.headings:
            item = QTreeWidgetItem(self.tree, [f"H{heading.level} · {heading.title}", ""])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Unchecked if heading.level == 1 else Qt.CheckState.Checked)
            depth = QSpinBox(self.tree)
            depth.setRange(1, 6)
            depth.setValue(min(6, heading_depth(heading, hierarchy, base_level=base_level)))
            depth.setEnabled(False)
            depth.valueChanged.connect(self.update_preview)
            self.tree.setItemWidget(item, 1, depth)
            self.depth_inputs.append(depth)
        self.tree.setColumnWidth(0, 420)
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

    def _hierarchy_changed(self, _index: int) -> None:
        manual = self.hierarchy_choice.currentData() == "manual"
        for depth in self.depth_inputs:
            depth.setEnabled(manual)
        self.update_preview()

    def _choose_color(self, key: str) -> None:
        initial = QColor(self.colors.get(key, "#ffffff"))
        chosen = QColorDialog.getColor(initial, self, self.text("toc.colors"))
        if chosen.isValid():
            value = chosen.name().upper()
            self.colors[key] = value
            self.color_buttons[key].setText(f'{self.text("toc.color_" + key)}: {value}')
            self.color_buttons[key].setStyleSheet(f"background-color: {value}; color: {'#000000' if chosen.lightness() > 127 else '#ffffff'};")
            self.update_preview()

    def _reset_colors(self) -> None:
        self.colors.clear()
        for key in ("background", "text", "link"):
            self.color_buttons[key].setText(
                f'{self.text("toc.color_" + key)}: {self.text("toc.unset")}'
            )
            self.color_buttons[key].setStyleSheet("")
        self.update_preview()

    def update_preview(self, _item: QTreeWidgetItem | None = None, _column: int = 0) -> None:
        """チェックのたびに元データから安全な生成計画を作り直す。"""
        selected: list[int] = []
        for index in range(self.tree.topLevelItemCount()):
            item: QTreeWidgetItem | None = self.tree.topLevelItem(index)
            if item is not None and item.checkState(0) == Qt.CheckState.Checked:
                selected.append(index)
        try:
            manual = self.hierarchy_choice.currentData() == "manual"
            self.plan = build_toc_plan(
                self.source, self.headings, selected, self.mode,
                "auto" if manual else self.hierarchy_choice.currentData(),
                self.insertion_position, id_mode=self.id_choice.currentData(),
                colors=self.colors,
                manual_depths={index: self.depth_inputs[index].value() for index in selected} if manual else None,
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
