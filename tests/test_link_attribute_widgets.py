"""Beginner controls preserve original attributes until an explicit Apply."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QPlainTextEdit, QWidget

from dialogs.link_attribute_widgets import (
    REL_VALUES,
    TARGET_VALUES,
    RelEditor,
    TargetEditor,
)
from dialogs.link_dialogs import (
    LinkCreateDialog,
    LinkManagerDialog,
    LinkPlanDialog,
    LinkSettingsDialog,
)
from dialogs.link_document_session import LinkDocumentSession
from editor.text_editor import TextEditor
from links.classifier import SiteDomainPolicy
from links.html_links import (
    LinkEditError,
    external_attributes_plan,
    find_links,
    update_link_plan,
)
from localization.translator import Translator


@pytest.fixture
def app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    assert isinstance(instance, QApplication)
    return instance


@pytest.mark.parametrize("language", ["ja", "en"])
@pytest.mark.parametrize("value", [*TARGET_VALUES, "_BLANK", "articlePreview"])
def test_editable_target_values_have_explanations_without_storing_labels(
    app: QApplication, language: str, value: str,
) -> None:
    parent = QWidget()
    translator = Translator(Path("resources"), language)
    editor = TargetEditor(translator.text, parent)
    assert editor.combo.isEditable()
    editor.setText(value)
    assert editor.text() == value
    assert editor.description.text() and not editor.description.text().startswith("links.")
    assert editor.combo.toolTip()
    editor.combo.setCurrentIndex(editor.combo.findData("_blank"))
    assert editor.text() == "_blank"
    assert editor.combo.currentText() != editor.text()
    editor.combo.setEditText("customReport")
    assert editor.text() == "customReport"
    assert editor.combo.insertPolicy() == QComboBox.InsertPolicy.NoInsert


def test_rel_multiselect_keeps_original_case_order_whitespace_and_custom_values(app: QApplication) -> None:
    parent = QWidget()
    editor = RelEditor(Translator(Path("resources"), "ja").text, parent)
    original = "  NOFOLLOW\tCustom-Value  noopener  "
    editor.setText(original)
    assert editor.text() == original
    assert editor.checkboxes["custom-value"].isChecked()
    editor.checkboxes["sponsored"].setChecked(True)
    assert editor.text() == "NOFOLLOW Custom-Value noopener sponsored"
    editor.checkboxes["sponsored"].setChecked(False)
    assert editor.text() == original
    editor.checkboxes["custom-value"].setChecked(False)
    assert editor.text() == "NOFOLLOW noopener"
    editor.setText("ugc")
    assert "custom-value" not in editor.checkboxes
    assert editor.text() == "ugc"


def test_rel_all_options_are_independent_and_do_not_duplicate_existing_tokens(app: QApplication) -> None:
    parent = QWidget()
    editor = RelEditor(Translator(Path("resources"), "en").text, parent)
    editor.setText("NoOpener")
    for checkbox in editor.checkboxes.values():
        assert checkbox.toolTip() and not checkbox.toolTip().startswith("links.")
        checkbox.setChecked(True)
    assert editor.text().split()[0] == "NoOpener"
    assert {token.lower() for token in editor.text().split()} == set(REL_VALUES)
    assert len(editor.text().split()) == len(REL_VALUES)
    for checkbox in editor.checkboxes.values():
        checkbox.setChecked(False)
    assert editor.text() == ""


def test_manager_preview_does_not_edit_until_apply_and_undo_restores_exact_source(app: QApplication) -> None:
    editor = TextEditor()
    source = '<p>😀<a href="/article" target="customReport" rel="NOFOLLOW  custom-token"><b>Link</b></a></p>'
    editor.setPlainText(source)
    editor.document().setModified(False)
    dialog = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), SiteDomainPolicy(),
                               Translator(Path("resources"), "ja").text, editor)
    assert dialog.target.text() == "customReport"
    assert dialog.rel.text() == "NOFOLLOW  custom-token"
    dialog.prepare_edit()
    assert dialog.pending is not None and not dialog.pending.edits
    dialog.target.combo.setCurrentIndex(dialog.target.combo.findData("_blank"))
    dialog.rel.checkboxes["noopener"].setChecked(True)
    dialog.rel.checkboxes["noreferrer"].setChecked(True)
    dialog.prepare_edit()
    assert editor.toPlainText() == source and not editor.document().isModified()
    assert not editor.document().isUndoAvailable()
    assert dialog.pending is not None
    assert 'target="_blank"' in dialog.pending.preview()
    assert 'rel="NOFOLLOW custom-token noopener noreferrer"' in dialog.pending.preview()
    dialog.apply_pending()
    assert '<b>Link</b>' in editor.toPlainText()
    assert 'target="_blank"' in editor.toPlainText()
    editor.undo()
    assert editor.toPlainText() == source
    editor.redo()
    assert 'target="_blank"' in editor.toPlainText()


def test_row_switch_loads_controls_and_discards_pending_edit(app: QApplication) -> None:
    editor = TextEditor()
    source = '<a href="/one" target="_blank" rel="ugc old-token">1</a><a href="/two" rel="sponsored">2</a>'
    editor.setPlainText(source)
    dialog = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), SiteDomainPolicy(), lambda key: key, editor)
    dialog.rel.checkboxes["noopener"].setChecked(True)
    dialog.prepare_edit()
    assert dialog.pending is not None
    item = dialog.tree.topLevelItem(1)
    assert item is not None
    dialog.tree.setCurrentItem(item)
    assert dialog.pending is None
    assert dialog.target.text() == "" and dialog.rel.text() == "sponsored"
    assert "old-token" not in dialog.rel.checkboxes
    assert editor.toPlainText() == source


def test_valid_rel_whitespace_is_retained_when_other_fields_change() -> None:
    source = '<a href="/old" rel="NOFOLLOW\tcustom-token">Link</a>'
    plan = update_link_plan(source, find_links(source)[0], "/new", "", "NOFOLLOW\tcustom-token")
    assert 'rel="NOFOLLOW\tcustom-token"' in plan.preview()
    with pytest.raises(LinkEditError):
        update_link_plan(source, find_links(source)[0], "/new", "", "nofollow\x00")


@pytest.mark.parametrize("language", ["ja", "en"])
def test_link_windows_expose_localized_help(app: QApplication, language: str) -> None:
    editor = TextEditor()
    source = '<a href="https://other.test">Link</a>'
    editor.setPlainText(source)
    text = Translator(Path("resources"), language).text
    policy = SiteDomainPolicy(("example.com",))
    manager = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), policy, text, editor)
    assert all(button.toolTip() and not button.toolTip().startswith("links.") for button in manager.buttons.values())
    assert manager.check_button.toolTip() and manager.timeout.toolTip() and manager.tree.toolTip()
    settings = LinkSettingsDialog(policy.domains, False, "", text, editor)
    assert settings.domains.toolTip() and settings.subdomains.toolTip() and settings.warn_target.toolTip()
    create = LinkCreateDialog("Link", 0, 4, policy, text, editor)
    assert create.href.toolTip() and create.label.toolTip() and create.preview.toolTip()
    plan = LinkPlanDialog(external_attributes_plan(source, policy), text, editor)
    preview = plan.findChild(QPlainTextEdit)
    assert preview is not None and preview.toolTip() and not preview.toolTip().startswith("links.")


def test_empty_link_list_clears_both_controls_after_refresh(app: QApplication) -> None:
    editor = TextEditor()
    editor.setPlainText('<a href="/one" target="_blank" rel="ugc custom-value">x</a>')
    dialog = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), SiteDomainPolicy(), lambda key: key, editor)
    editor.setPlainText("No links")
    dialog.refresh()
    assert not dialog.links
    assert dialog.target.text() == "" and dialog.rel.text() == ""
    assert "custom-value" not in dialog.rel.checkboxes
