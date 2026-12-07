"""Main-window wiring for stages 2–5; link logic lives outside main.py."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QDialog, QMenu, QMessageBox

from dialogs.link_dialogs import (
    LinkCreateDialog,
    LinkManagerDialog,
    LinkPlanDialog,
    LinkSettingsDialog,
)
from dialogs.link_document_session import LinkDocumentSession
from editor.edit_mode import EditMode
from links.classifier import SiteDomainPolicy
from links.html_links import LinkEditError, external_attributes_plan

if TYPE_CHECKING:
    from main import MainWindow


class LinkController:
    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.menu = QMenu(window)
        self.menu.setToolTipsVisible(True)
        self.actions = {}
        for key, callback in (("settings", self.settings), ("create", self.create),
                              ("bulk", self.bulk), ("manage", self.manage)):
            action = self.menu.addAction("")
            action.triggered.connect(callback)
            self.actions[key] = action
        self.menu.aboutToShow.connect(self.update_enabled)
        self.retranslate()

    def retranslate(self) -> None:
        self.menu.setTitle(self.window.translator.text("links.menu"))
        for key, action in self.actions.items():
            action.setText(self.window.translator.text("links." + key))
            help_text = self.window.translator.text("links.help.menu_" + key)
            action.setToolTip(help_text)
            action.setStatusTip(help_text)

    def update_enabled(self) -> None:
        enabled = self.window._active_edit_mode() in {EditMode.HTML, EditMode.WORDPRESS}
        for key in ("create", "bulk", "manage"):
            self.actions[key].setEnabled(enabled)

    @staticmethod
    def _exec(dialog: QDialog) -> int:
        try:
            return dialog.exec()
        finally:
            dialog.deleteLater()

    def settings(self) -> None:
        window = self.window
        dialog = LinkSettingsDialog(window.link_site_domains, window.link_include_subdomains,
                                    window.link_settings_error, window.translator.text, window,
                                    warn_external_target=window.link_warn_external_target)
        if self._exec(dialog) != QDialog.DialogCode.Accepted or dialog.policy is None:
            return
        previous = window.link_site_domains, window.link_include_subdomains, window.link_settings_error
        previous_warning = window.link_warn_external_target
        window.link_site_domains = dialog.policy.domains
        window.link_include_subdomains = dialog.policy.include_subdomains
        window.link_settings_error = ""
        window.link_warn_external_target = dialog.warn_target.isChecked()
        try:
            window._save_settings()
        except (OSError, ValueError):
            window.link_site_domains, window.link_include_subdomains, window.link_settings_error = previous
            window.link_warn_external_target = previous_warning
            QMessageBox.warning(window, window.translator.text("links.settings"),
                                window.translator.text("links.save_failed"))

    def _session(self) -> tuple[LinkDocumentSession, SiteDomainPolicy]:
        window = self.window
        editor = window._current_editor()
        if editor is None or window._active_edit_mode() not in {EditMode.HTML, EditMode.WORDPRESS}:
            raise LinkEditError("html_mode_required")
        if window.link_settings_error:
            raise LinkEditError("invalid_domain_settings")
        policy = SiteDomainPolicy(window.link_site_domains, window.link_include_subdomains)
        session = LinkDocumentSession(
            editor, lambda: window._current_editor() is editor
            and window._active_edit_mode() in {EditMode.HTML, EditMode.WORDPRESS},
        )
        return session, policy

    def _failed(self) -> None:
        self.window.statusBar().showMessage(self.window.translator.text("links.operation_failed"), 10000)

    def create(self) -> None:
        try:
            session, policy = self._session()
            cursor = session.editor.textCursor()
            start = session.editor.cursor_position_to_text_position(cursor.selectionStart())
            end = session.editor.cursor_position_to_text_position(cursor.selectionEnd())
            dialog = LinkCreateDialog(session.source, start, end, policy,
                                      self.window.translator.text, self.window)
            if self._exec(dialog) == QDialog.DialogCode.Accepted and dialog.plan is not None:
                session.apply(dialog.plan)
        except (LinkEditError, RuntimeError):
            self._failed()

    def bulk(self) -> None:
        try:
            session, policy = self._session()
            plan = external_attributes_plan(session.source, policy)
            dialog = LinkPlanDialog(plan, self.window.translator.text, self.window)
            if self._exec(dialog) == QDialog.DialogCode.Accepted:
                session.apply(plan)
        except (LinkEditError, RuntimeError):
            self._failed()

    def manage(self) -> None:
        try:
            session, policy = self._session()
            dialog = LinkManagerDialog(session, policy, self.window.translator.text, self.window)
            self._exec(dialog)
        except (LinkEditError, RuntimeError):
            self._failed()
