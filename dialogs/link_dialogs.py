"""Explicit, offline link settings, creation and review dialogs."""

from __future__ import annotations

from collections.abc import Callable
from html import unescape

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dialogs.link_attribute_widgets import RelEditor, TargetEditor
from dialogs.link_checker import LinkChecker
from dialogs.link_document_session import LinkDocumentSession
from links.check_targets import HttpCheckResult, check_targets
from links.classifier import LinkKind, SiteDomainPolicy, classify_link
from links.html_links import (
    LinkEditError,
    LinkPlan,
    create_link_plan,
    external_attributes_plan,
    find_links,
    update_link_plan,
)


class LinkSettingsDialog(QDialog):
    def __init__(
        self, domains: tuple[str, ...], include_subdomains: bool, error: str,
        text: Callable[[str], str], parent: QWidget,
        *, warn_external_target: bool = False,
    ) -> None:
        super().__init__(parent)
        self.text = text
        self.policy: SiteDomainPolicy | None = None
        self.setWindowTitle(text("links.settings"))
        layout = QVBoxLayout(self)
        hint = QLabel(text("links.domain_hint"), self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.domains = QPlainTextEdit(self)
        self.domains.setPlainText("\n".join(domains))
        self.domains.setToolTip(text("links.domain_hint"))
        layout.addWidget(self.domains)
        self.subdomains = QCheckBox(text("links.include_subdomains"), self)
        self.subdomains.setChecked(include_subdomains)
        self.subdomains.setToolTip(text("links.help.subdomains"))
        layout.addWidget(self.subdomains)
        self.warn_target = QCheckBox(text("links.warn_external_target"), self)
        self.warn_target.setChecked(warn_external_target)
        self.warn_target.setToolTip(text("links.help.warn_target"))
        layout.addWidget(self.warn_target)
        self.error = QLabel(text("links.invalid_settings") if error else "", self)
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(540, 320)

    def accept(self) -> None:
        try:
            # Whitespace around individual setting lines is UI formatting only.
            domains = tuple(line.strip() for line in self.domains.toPlainText().splitlines() if line.strip())
            self.policy = SiteDomainPolicy(domains, self.subdomains.isChecked())
        except ValueError:
            self.error.setText(self.text("links.invalid_settings"))
            return
        super().accept()


def plan_preview(plan: LinkPlan) -> str:
    return "\n\n".join(
        f"- {plan.source[edit.start:edit.end]}\n+ {edit.replacement}" for edit in plan.edits
    )


class LinkPlanDialog(QDialog):
    """A frozen, reviewable plan. The caller validates and applies after accept."""

    def __init__(self, plan: LinkPlan, text: Callable[[str], str], parent: QWidget) -> None:
        super().__init__(parent)
        self.plan = plan
        self.setWindowTitle(text("links.bulk"))
        layout = QVBoxLayout(self)
        hint = QLabel(text("links.bulk_hint"), self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(QLabel(f'{text("links.changed")}: {plan.changed_links} / '
                                f'{text("links.skipped")}: {plan.skipped_links}', self))
        preview = QPlainTextEdit(self)
        preview.setReadOnly(True)
        preview.setPlainText(plan_preview(plan))
        preview.setToolTip(text("links.help.preview"))
        layout.addWidget(preview)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel, parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Apply).setEnabled(bool(plan.edits))
        buttons.button(QDialogButtonBox.StandardButton.Apply).setToolTip(text("links.help.apply"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setToolTip(text("links.help.close"))
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(850, 500)


class LinkCreateDialog(QDialog):
    def __init__(
        self, source: str, start: int, end: int, policy: SiteDomainPolicy,
        text: Callable[[str], str], parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self.source, self.start, self.end = source, start, end
        self.policy, self.text = policy, text
        self.plan: LinkPlan | None = None
        self.setWindowTitle(text("links.create"))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.href = QLineEdit(self)
        self.label = QLineEdit(unescape(source[start:end]), self)
        form.addRow(text("links.href"), self.href)
        form.addRow(text("links.label"), self.label)
        layout.addLayout(form)
        hint = QLabel(text("links.create_hint"), self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.preview = QPlainTextEdit(self)
        self.preview.setReadOnly(True)
        layout.addWidget(self.preview)
        self.error = QLabel(self)
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, parent=self,
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText(text("links.apply"))
        self.apply_button.setToolTip(text("links.help.apply"))
        self.href.setToolTip(text("links.help.href"))
        self.label.setToolTip(text("links.help.label"))
        self.preview.setToolTip(text("links.help.preview"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.href.textChanged.connect(self.update_preview)
        self.label.textChanged.connect(self.update_preview)
        self.update_preview()
        self.resize(650, 380)

    def update_preview(self) -> None:
        self.plan = None
        try:
            self.plan = create_link_plan(self.source, self.start, self.end,
                                         self.href.text(), self.label.text(), self.policy)
        except LinkEditError:
            self.error.setText(self.text("links.invalid_create"))
        else:
            self.error.clear()
        self.apply_button.setEnabled(self.plan is not None)
        self.preview.setPlainText(plan_preview(self.plan) if self.plan else "")

    def accept(self) -> None:
        self.update_preview()
        if self.plan is not None:
            super().accept()


class LinkManagerDialog(QDialog):
    """Manual refresh; the source snapshot is checked before every operation."""

    def __init__(
        self, session: LinkDocumentSession, policy: SiteDomainPolicy,
        text: Callable[[str], str], parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self.session, self.policy, self.text = session, policy, text
        self.links = find_links(session.source)
        self.pending: LinkPlan | None = None
        self.checker = LinkChecker(self)
        self.check_rows: dict[str, tuple[int, ...]] = {}
        self.setWindowTitle(text("links.manage"))
        layout = QVBoxLayout(self)
        help_label = QLabel(text("links.help.manager_flow"), self)
        help_label.setWordWrap(True)
        layout.addWidget(help_label)
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels([text("links." + key) for key in
                                   ("line", "label", "kind", "href", "target", "rel", "status", "http_result", "final_url")])
        self.tree.setRootIsDecorated(False)
        self.tree.setSortingEnabled(False)
        self.tree.header().setStretchLastSection(False)
        for column, width in enumerate((45, 170, 85, 330, 90, 170, 170, 190, 330)):
            self.tree.setColumnWidth(column, width)
        self.tree.header().moveSection(7, 3)
        self.tree.header().moveSection(8, 4)
        layout.addWidget(self.tree)
        form = QFormLayout()
        self.href = QLineEdit(self)
        self.target = TargetEditor(text, self)
        self.rel = RelEditor(text, self)
        self.href.setToolTip(text("links.help.href"))
        for key, field in (("href", self.href), ("target", self.target), ("rel", self.rel)):
            if key == "rel":
                rel_scroll = QScrollArea(self)
                rel_scroll.setWidgetResizable(True)
                rel_scroll.setWidget(field)
                rel_scroll.setMinimumHeight(140)
                rel_scroll.setMaximumHeight(190)
                form.addRow(text("links." + key), rel_scroll)
            else:
                form.addRow(text("links." + key), field)
            field.textChanged.connect(self.invalidate_preview)
        layout.addLayout(form)
        self.preview = QPlainTextEdit(self)
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(130)
        self.preview.setToolTip(text("links.help.preview"))
        layout.addWidget(self.preview)
        self.error = QLabel(self)
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        network_row = QHBoxLayout()
        self.check_button = QPushButton(text("links.check"), self)
        self.stop_button = QPushButton(text("links.cancel_check"), self)
        self.stop_button.setEnabled(False)
        self.timeout = QSpinBox(self)
        self.timeout.setRange(1, 60)
        self.timeout.setValue(10)
        self.allow_private_network = QCheckBox(text("links.allow_private_network"), self)
        self.allow_private_network.setToolTip(text("links.help.allow_private_network"))
        network_row.addWidget(self.check_button)
        network_row.addWidget(self.stop_button)
        network_row.addWidget(QLabel(text("links.timeout_seconds"), self))
        network_row.addWidget(self.timeout)
        self.check_progress = QLabel(text("links.check_hint"), self)
        self.check_progress.setWordWrap(True)
        network_row.addWidget(self.check_progress, 1)
        layout.addLayout(network_row)
        layout.addWidget(self.allow_private_network)
        row = QHBoxLayout()
        self.buttons: dict[str, QPushButton] = {}
        for key, callback in (("refresh", self.refresh), ("jump", self.jump), ("open", self.open_url),
                              ("preview", self.prepare_edit), ("bulk", self.prepare_bulk),
                              ("apply", self.apply_pending), ("close", self.reject)):
            button = QPushButton(text("links." + key), self)
            button.clicked.connect(callback)
            self.buttons[key] = button
            button.setToolTip(text("links.help." + key))
            row.addWidget(button)
        layout.addLayout(row)
        self.tree.currentItemChanged.connect(self.selection_changed)
        self.check_button.clicked.connect(self.start_checks)
        self.stop_button.clicked.connect(self.checker.cancel)
        self.checker.result_ready.connect(self.check_result)
        self.checker.progress.connect(self.update_check_progress)
        self.checker.finished.connect(self.check_finished)
        self.tree.setToolTip(text("links.help.list"))
        self.check_button.setToolTip(text("links.help.check"))
        self.stop_button.setToolTip(text("links.help.cancel_check"))
        self.timeout.setToolTip(text("links.help.timeout"))
        self.populate()
        self.resize(1150, min(820, max(650, self.screen().availableGeometry().height() - 80)))

    def populate(self) -> None:
        self.tree.clear()
        for link in self.links:
            kind = classify_link(link.value("href"), self.policy).kind
            QTreeWidgetItem(self.tree, [str(link.line), link.label, self.text("links.kind_" + kind.value),
                                      link.value("href"), link.value("target"), link.value("rel"),
                                      self.text("links.editable" if link.editable else "links.ambiguous")])
        first = self.tree.topLevelItem(0)
        if first is not None:
            self.tree.setCurrentItem(first)
        self.invalidate_preview()
        if not self.links:
            self.href.clear()
            self.target.setText("")
            self.rel.setText("")

    def selected_index(self) -> int:
        item = self.tree.currentItem()
        return self.tree.indexOfTopLevelItem(item) if item is not None else -1

    def selection_changed(self) -> None:
        index = self.selected_index()
        if index >= 0:
            link = self.links[index]
            self.href.setText(link.value("href"))
            self.target.setText(link.value("target"))
            self.rel.setText(link.value("rel"))
        self.invalidate_preview()

    def invalidate_preview(self) -> None:
        self.pending = None
        self.preview.clear()
        self.buttons["apply"].setEnabled(False)

    def _failed(self) -> None:
        self.invalidate_preview()
        self.error.setText(self.text("links.operation_failed"))

    def refresh(self) -> None:
        self.checker.cancel()
        self.check_rows.clear()
        try:
            if not self.session.is_current():
                raise LinkEditError("stale_target")
            self.session = LinkDocumentSession(self.session.editor, self.session.is_current)
            self.links = find_links(self.session.source)
            self.error.clear()
            self.populate()
        except (LinkEditError, RuntimeError):
            self._failed()

    def prepare_edit(self) -> None:
        try:
            self.session.validate()
            index = self.selected_index()
            if index < 0:
                raise LinkEditError("no_selection")
            self.pending = update_link_plan(self.session.source, self.links[index],
                                             self.href.text(), self.target.text(), self.rel.text())
            self.show_pending()
        except LinkEditError:
            self._failed()

    def prepare_bulk(self) -> None:
        try:
            self.session.validate()
            self.pending = external_attributes_plan(self.session.source, self.policy)
            self.show_pending()
        except LinkEditError:
            self._failed()

    def show_pending(self) -> None:
        if self.pending is not None:
            self.preview.setPlainText(plan_preview(self.pending))
            self.buttons["apply"].setEnabled(bool(self.pending.edits))
            self.error.setText(f'{self.text("links.changed")}: {self.pending.changed_links} / '
                               f'{self.text("links.skipped")}: {self.pending.skipped_links}')

    def apply_pending(self) -> None:
        try:
            if self.pending is not None:
                self.session.apply(self.pending)
                self.refresh()
        except LinkEditError:
            self._failed()

    def jump(self) -> None:
        try:
            index = self.selected_index()
            if index >= 0:
                self.session.jump(self.links[index].start)
        except LinkEditError:
            self._failed()

    def open_url(self) -> None:
        try:
            self.session.validate()
            index = self.selected_index()
            if index < 0:
                return
            href = self.links[index].value("href")
            if classify_link(href, self.policy).kind not in {LinkKind.EXTERNAL, LinkKind.INTERNAL}:
                raise LinkEditError("unsupported_href")
            if href.startswith("//"):
                href = "https:" + href
            if not QDesktopServices.openUrl(QUrl(href, QUrl.ParsingMode.StrictMode)):
                raise LinkEditError("open_failed")
        except LinkEditError:
            self._failed()

    def start_checks(self) -> None:
        try:
            self.session.validate()
            if self.checker.running:
                return
            self.check_rows = check_targets(self.links)
            for row in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(row)
                if item is not None:
                    item.setText(7, self.text("links.check_skipped"))
                    item.setText(8, "")
                    item.setToolTip(7, "")
            for rows in self.check_rows.values():
                for row in rows:
                    item = self.tree.topLevelItem(row)
                    if item is not None:
                        item.setText(7, self.text("links.check_pending"))
            self.check_button.setEnabled(False)
            self.stop_button.setEnabled(True)
            self.timeout.setEnabled(False)
            self.allow_private_network.setEnabled(False)
            self.checker.start(list(self.check_rows), timeout_ms=self.timeout.value() * 1000,
                               allow_private_network=self.allow_private_network.isChecked())
        except (LinkEditError, ValueError):
            self.check_finished()
            self._failed()

    def check_result(self, result: HttpCheckResult) -> None:
        try:
            self.session.validate()
        except LinkEditError:
            self.checker.cancel()
            self._failed()
            return
        label = self.text("links.http_" + result.outcome)
        if result.status is not None:
            label += f" ({result.status})"
        for row in self.check_rows.get(result.requested_url, ()):
            item = self.tree.topLevelItem(row)
            if item is not None:
                item.setText(7, label)
                item.setText(8, result.final_url)
                item.setToolTip(7, "\n".join((*result.redirects, result.detail)))

    def update_check_progress(self, completed: int, total: int) -> None:
        self.check_progress.setText(f'{self.text("links.check_progress")}: {completed} / {total}')

    def check_finished(self) -> None:
        self.check_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.timeout.setEnabled(True)
        self.allow_private_network.setEnabled(True)

    def done(self, result: int) -> None:
        self.checker.cancel()
        super().done(result)
