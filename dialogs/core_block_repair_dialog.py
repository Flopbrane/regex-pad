"""候補を個別に選び、変更前後を確認するダイアログ。"""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from localization.translator import Translator
from search.core_block_repair import RepairCandidate


class CoreBlockRepairDialog(QDialog):
    """コアブロックの修復候補を選び、変更前後を比較する画面。"""
    def __init__(
        self, candidates: list[RepairCandidate], target: str, translator: Translator, parent: QWidget,
    ) -> None:
        """候補一覧、比較欄と確定ボタンを組み立てる。"""
        super().__init__(parent)
        self.candidates: list[RepairCandidate] = []
        self.fresh = False
        self.applied = False
        self.translator = translator
        self.resize(820, 480)
        layout = QVBoxLayout(self)
        target_label = QLabel(target, self)
        target_label.setTextFormat(Qt.TextFormat.PlainText)
        target_label.setWordWrap(True)
        layout.addWidget(target_label)
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

        self.list = QListWidget(self)
        layout.addWidget(self.list, 1)
        self.reason = QLabel(self)
        self.reason.setWordWrap(True)
        self.reason.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.reason)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        self.before_label, self.before = self._preview_panel(split)
        self.after_label, self.after = self._preview_panel(split)
        layout.addWidget(split, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Close, self,
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.refresh_button = buttons.addButton("", QDialogButtonBox.ButtonRole.ActionRole)
        self.close_button = buttons.button(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.list.itemChanged.connect(self._selection_changed)
        self.list.currentRowChanged.connect(self._show_candidate)
        self.set_candidates(candidates)
        self.apply_language()

    def apply_language(self) -> None:
        """選択や無効化状態を保ち、表示中の文言を切り替える。"""
        text = self.translator.text
        self.setWindowTitle(text("core_repair.title"))
        self.before_label.setText(text("core_repair.before"))
        self.after_label.setText(text("core_repair.after"))
        self.apply_button.setText(text("core_repair.apply"))
        self.refresh_button.setText(text("core_repair.refresh"))
        self.close_button.setText(text("core_repair.close"))
        with QSignalBlocker(self.list):
            for row, candidate in enumerate(self.candidates):
                self.list.item(row).setText(self._row_text(candidate))
        self._update_status()
        self._show_candidate(self.list.currentRow() if self.fresh else -1)

    def _row_text(self, candidate: RepairCandidate) -> str:
        """根拠レベルと修復方向を含む行ラベルを作る。"""
        text = self.translator.text
        direction = {
            "prefer_html": "core_repair.direction.prefer_html",
            "prefer_json": "core_repair.direction.prefer_json",
        }.get(candidate.reason)
        changes = " / ".join(candidate.details)
        if direction is not None:
            changes = f"{text(direction)} · {changes}"
        return text(
            "core_repair.row", line=candidate.line, block=candidate.block,
            evidence=text(f"core_repair.evidence.{candidate.evidence_level}"), changes=changes,
        )

    def set_candidates(self, candidates: list[RepairCandidate], applied: bool = False) -> None:
        """最新の候補を未選択で表示する。"""
        self.candidates = candidates
        self.fresh = True
        self.applied = applied
        with QSignalBlocker(self.list):
            self.list.clear()
            for candidate in candidates:
                item = QListWidgetItem(self._row_text(candidate))
                if candidate.can_apply:
                    item.setCheckState(Qt.CheckState.Unchecked)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                self.list.addItem(item)
            self.list.setCurrentRow(0 if candidates else -1)
        self.list.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self._update_status()
        self._show_candidate(self.list.currentRow())
        self._update_apply()

    def invalidate(self, available: bool) -> None:
        """古い候補の選択と適用を停止し、再チェックの可否を反映する。"""
        if not self.fresh and self.refresh_button.isEnabled() == available:
            return
        self.fresh = False
        self.list.setEnabled(False)
        self.refresh_button.setEnabled(available)
        self._update_status()
        self._show_candidate(-1)
        self._update_apply()

    @staticmethod
    def _preview_panel(split: QSplitter) -> tuple[QLabel, QPlainTextEdit]:
        """ラベル付きの読み取り専用プレビュー欄を作る。"""
        panel = QWidget(split)
        layout = QVBoxLayout(panel)
        label = QLabel(panel)
        layout.addWidget(label)
        preview = QPlainTextEdit(panel)
        preview.setReadOnly(True)
        layout.addWidget(preview)
        split.addWidget(panel)
        return label, preview

    def selected_repairs(self) -> list[RepairCandidate]:
        """チェックされた修復候補を返す。"""
        return [
            candidate for row, candidate in enumerate(self.candidates)
            if candidate.can_apply and self.list.item(row).checkState() == Qt.CheckState.Checked
        ]

    def _selection_changed(self, changed: QListWidgetItem) -> None:
        """同じ競合や重なる変更範囲の別候補を解除する。"""
        row = self.list.row(changed)
        candidate = self.candidates[row]
        if candidate.can_apply and changed.checkState() == Qt.CheckState.Checked:
            with QSignalBlocker(self.list):
                for index, other in enumerate(self.candidates):
                    if index == row or not other.can_apply:
                        continue
                    same_conflict = candidate.conflict_group is not None and candidate.conflict_group == other.conflict_group
                    overlaps = candidate.start < other.end and other.start < candidate.end
                    if same_conflict or overlaps:
                        self.list.item(index).setCheckState(Qt.CheckState.Unchecked)
        self._update_apply()

    def _update_status(self) -> None:
        """候補と文書の状態に応じた案内を現在の言語で表示する。"""
        text = self.translator.text
        if not self.fresh:
            key = "core_repair.stale" if self.refresh_button.isEnabled() else "core_repair.target_unavailable"
            self.message.setText(text(key))
            return
        if any(candidate.can_apply for candidate in self.candidates):
            key = "core_repair.instructions"
        else:
            key = "core_repair.reference_only" if self.candidates else "core_repair.empty"
        status = text(key)
        self.message.setText(text("core_repair.applied", status=status) if self.applied else status)

    def _update_apply(self) -> None:
        """候補が選択されている場合だけ適用ボタンを有効にする。"""
        self.apply_button.setEnabled(self.fresh and bool(self.selected_repairs()))

    def _show_candidate(self, row: int) -> None:
        """指定候補の根拠と変更前後の文字列を表示する。"""
        candidate = self.candidates[row] if 0 <= row < len(self.candidates) else None
        reason = ""
        if candidate is not None:
            reason = self.translator.text(f"core_repair.reason.{candidate.reason}")
            if candidate.evidence:
                reason += "\n" + self.translator.text("core_repair.sources", sources=", ".join(candidate.evidence))
        self.reason.setText(reason)
        self.before.setPlainText((candidate.preview_before or candidate.before) if candidate else "")
        self.after.setPlainText((candidate.preview_after or candidate.after) if candidate else "")
