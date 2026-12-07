"""Stages 2–5: portable settings, preserved HTML and explicit GUI application."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QDialog

from dialogs.link_dialogs import (
    LinkCreateDialog,
    LinkManagerDialog,
    LinkPlanDialog,
    LinkSettingsDialog,
)
from dialogs.link_document_session import LinkDocumentSession
from dialogs.options_dialog import OptionsDialog
from editor.edit_mode import EditMode
from editor.text_editor import TextEditor
from links.classifier import SiteDomainPolicy
from links.html_links import (
    LinkEdit,
    LinkEditError,
    LinkPlan,
    create_link_plan,
    external_attributes_plan,
    find_links,
    update_link_plan,
)
from main import MainWindow
from settings.settings_manager import EditorSettings, SettingsManager

POLICY = SiteDomainPolicy(("example.com",))


@pytest.fixture
def app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def test_settings_round_trip_and_legacy_defaults(tmp_path: Path) -> None:
    manager = SettingsManager(tmp_path / "settings.json")
    assert manager.load().link_site_domains == ()
    values = asdict(EditorSettings(link_site_domains=("EXAMPLE.COM.", "例え.テスト"),
                                   link_include_subdomains=True))
    manager.save(**values)
    settings = manager.load()
    assert settings.link_site_domains == ("example.com", "xn--r8jz45g.xn--zckzah")
    assert settings.link_include_subdomains
    assert not settings.link_settings_error
    assert settings.word_wrap_enabled is False
    data = json.loads(manager.settings_path.read_text(encoding="utf-8"))
    assert isinstance(data["link_site_domains"], list)


@pytest.mark.parametrize("value", ["example.com", [1], ["https://example.com"], ["bad_host"], None])
def test_invalid_stored_domains_are_diagnosed(tmp_path: Path, value: object) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"link_site_domains": value}), encoding="utf-8")
    settings = SettingsManager(path).load()
    assert settings.link_site_domains == ()
    assert settings.link_settings_error


def test_invalid_settings_cannot_overwrite_a_saved_file(tmp_path: Path) -> None:
    manager = SettingsManager(tmp_path / "settings.json")
    values = asdict(EditorSettings(link_site_domains=("example.com",)))
    manager.save(**values)
    before = manager.settings_path.read_bytes()
    values["link_site_domains"] = ("https://bad.test",)
    with pytest.raises(ValueError):
        manager.save(**values)
    assert manager.settings_path.read_bytes() == before


def test_invalid_domain_diagnostic_survives_unrelated_saves(tmp_path: Path) -> None:
    manager = SettingsManager(tmp_path / "settings.json")
    manager.settings_path.write_text('{"link_site_domains":["bad_host"]}', encoding="utf-8")
    values = asdict(manager.load())
    manager.save(**values)
    assert manager.load().link_settings_error


def test_discovery_ignores_comments_and_raw_text_and_decodes_once() -> None:
    source = ('<!-- <a href="https://ignored.test">x</a> -->\n'
              '<script>const s = \'<a href="x">x</a>\';</script>'
              '<style>/* <a href="x">x</a> */</style>'
              '<textarea><a href="x">x</a></textarea>'
              '<a href="https://other.test/?x=1&amp;y=&amp;amp;"><strong>A &amp; B</strong></a>')
    links = find_links(source)
    assert len(links) == 1
    assert links[0].line == 2
    assert links[0].label == "A & B"
    assert links[0].value("href") == "https://other.test/?x=1&y=&amp;"
    assert source[links[0].start:links[0].end].startswith("<a href=")


@pytest.mark.parametrize("source", [
    '<a href="https://other.test" href="https://example.com">x</a>',
    '<a href="https://other.test" TARGET="x" target="y">x</a>',
    '<a href="https://other.test">unclosed',
    '<a href="https://other.test"/>',
    '<a href="https://other.test"><a href="https://another.test">x</a></a>',
    '<a href="https://other.test"rel="x">x</a>',
])
def test_ambiguous_anchors_are_not_bulk_edited(source: str) -> None:
    plan = external_attributes_plan(source, POLICY)
    assert not plan.edits
    assert plan.skipped_links
    assert plan.preview() == source


def test_bulk_preserves_blocks_children_and_existing_attributes() -> None:
    source = ('<!-- wp:paragraph -->\n<p>😀 '
              '<A class="button" href=\'https://other.test/?x=1&amp;y=2\' TARGET="named" '
              'rel="nofollow ugc NOOPENER"><strong>Link</strong></A>'
              '<a href="https://example.com">own</a><a href="/relative">rel</a>'
              '<a href="#id">page</a><a href="mailto:x@y.test">mail</a>'
              '<a href="javascript:alert(1)">script</a></p>\n<!-- /wp:paragraph -->')
    plan = external_attributes_plan(source, POLICY)
    result = plan.preview()
    assert plan.changed_links == 1
    assert 'TARGET="named"' in result
    assert 'rel="nofollow ugc NOOPENER noreferrer"' in result
    assert "href='https://other.test/?x=1&amp;y=2'" in result
    assert '<strong>Link</strong></A>' in result
    assert result[:source.index("<A")] == source[:source.index("<A")]
    assert result[result.index("</A>"):] == source[source.index("</A>"):]
    assert not external_attributes_plan(result, POLICY).edits


def test_bulk_preserves_empty_target_and_unquoted_rel_tokens() -> None:
    source = '<a href="//other.test" target="" rel=nofollow>x</a>'
    result = external_attributes_plan(source, POLICY).preview()
    assert 'target=""' in result
    assert 'rel="nofollow noopener noreferrer"' in result
    assert result.count("target=") == 1


def test_bulk_requires_domains() -> None:
    with pytest.raises(LinkEditError):
        external_attributes_plan('<a href="https://other.test">x</a>', SiteDomainPolicy())


def test_edit_only_second_occurrence_and_keep_markup() -> None:
    source = '<a href="/old"><b>First</b></a>😀<a href="/old"><em>Second</em></a>'
    links = find_links(source)
    result = update_link_plan(source, links[1], "/new?x=1&y=2", "_self", "ugc").preview()
    assert result.startswith('<a href="/old"><b>First</b></a>😀')
    assert 'href="/new?x=1&amp;y=2"' in result
    assert '<em>Second</em></a>' in result


@pytest.mark.parametrize("href", ["https://other.test/?a=1&b=2", "https://example.com/p", "#id", "/p"])
def test_creation_classifies_and_escapes(href: str) -> None:
    source = '<!-- wp:paragraph --><p>A &amp; B</p><!-- /wp:paragraph -->'
    start, end = source.index("A &amp; B"), source.index("</p>")
    result = create_link_plan(source, start, end, href, "A & B", POLICY).preview()
    assert '>A &amp; B</a>' in result
    assert ('target="_blank"' in result) == href.startswith("https://other.test")
    assert '<!-- wp:paragraph -->' in result
    assert '<!-- /wp:paragraph -->' in result


@pytest.mark.parametrize(("source", "position"), [
    ('<a href="/old">label</a>', 16),
    ('<!-- comment -->', 5),
    ('<script>value</script>', 10),
    ('<textarea>value</textarea>', 12),
    ('<p title="value">text</p>', 12),
    ('<p>A &amp; B</p>', 8),
])
def test_creation_rejects_unsafe_insertion_context(source: str, position: int) -> None:
    with pytest.raises(LinkEditError):
        create_link_plan(source, position, position, "/new", "link", POLICY)


def test_creation_rejects_selected_markup() -> None:
    with pytest.raises(LinkEditError):
        create_link_plan("<strong>text</strong>", 0, 21, "/new", "text", POLICY)


def test_session_one_step_undo_redo_with_utf16(app: QApplication) -> None:
    editor = TextEditor()
    source = '😀<a href="https://other.test">一</a>😀<a href="https://another.test">二</a>'
    editor.setPlainText(source)
    editor.document().setModified(False)
    session = LinkDocumentSession(editor, lambda: True)
    plan = external_attributes_plan(source, POLICY)
    session.apply(plan)
    assert editor.toPlainText() == plan.preview()
    editor.undo()
    assert editor.toPlainText() == source
    editor.redo()
    assert editor.toPlainText() == plan.preview()


@pytest.mark.parametrize("change", ["text", "tab", "document", "undo"])
def test_session_refuses_stale_targets(app: QApplication, change: str) -> None:
    editor = TextEditor()
    source = '<a href="https://other.test">x</a>'
    editor.setPlainText(source)
    current = [True]
    session = LinkDocumentSession(editor, lambda: current[0])
    plan = external_attributes_plan(source, POLICY)
    if change == "tab":
        current[0] = False
    elif change == "document":
        editor.setPlainText(source + "new")
    else:
        editor.insertPlainText("changed")
        if change == "undo":
            editor.undo()
    before = editor.toPlainText()
    with pytest.raises(LinkEditError):
        session.apply(plan)
    assert editor.toPlainText() == before


def test_session_refuses_overlapping_edits(app: QApplication) -> None:
    editor = TextEditor()
    editor.setPlainText("abcdef")
    session = LinkDocumentSession(editor, lambda: True)
    with pytest.raises(LinkEditError):
        session.apply(LinkPlan("abcdef", (LinkEdit(1, 4, "x"), LinkEdit(3, 5, "y"))))
    assert editor.toPlainText() == "abcdef"


def test_session_respects_read_only_editor(app: QApplication) -> None:
    editor = TextEditor()
    source = '<a href="https://other.test">x</a>'
    editor.setPlainText(source)
    session = LinkDocumentSession(editor, lambda: True)
    editor.setReadOnly(True)
    with pytest.raises(LinkEditError):
        session.apply(external_attributes_plan(source, POLICY))
    assert editor.toPlainText() == source


def test_settings_dialog_validates_and_cancel_does_not_save(app: QApplication) -> None:
    parent = TextEditor()
    dialog = LinkSettingsDialog((), False, "", lambda key: key, parent)
    dialog.domains.setPlainText("https://bad.test")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog.error.text()
    dialog.domains.setPlainText("EXAMPLE.COM\nwww.example.com")
    dialog.accept()
    assert dialog.policy is not None and dialog.policy.domains == ("example.com", "www.example.com")


def test_cancelled_dialogs_keep_text_dirty_state_and_undo_history(app: QApplication) -> None:
    editor = TextEditor()
    source = '<p>text <a href="https://other.test">link</a></p>'
    editor.setPlainText(source)
    editor.document().setModified(False)
    assert not editor.document().isUndoAvailable()
    create = LinkCreateDialog(source, 3, 7, POLICY, lambda key: key, editor)
    create.href.setText("/new")
    assert create.plan is not None
    create.reject()
    bulk = LinkPlanDialog(external_attributes_plan(source, POLICY), lambda key: key, editor)
    bulk.reject()
    manager = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), POLICY, lambda key: key, editor)
    manager.href.setText("/new")
    manager.prepare_edit()
    assert manager.pending is not None
    manager.reject()
    assert editor.toPlainText() == source
    assert not editor.document().isModified()
    assert not editor.document().isUndoAvailable()


def test_manager_preview_apply_refresh_jump_and_safe_open(
    app: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    editor = TextEditor()
    source = '😀<a href="/old"><b>First</b></a>\n<a href="/old"><em>Second</em></a>'
    editor.setPlainText(source)
    session = LinkDocumentSession(editor, lambda: True)
    dialog = LinkManagerDialog(session, POLICY, lambda key: key, editor)
    second = dialog.tree.topLevelItem(1)
    assert second is not None
    dialog.tree.setCurrentItem(second)
    dialog.href.setText("/new")
    dialog.prepare_edit()
    assert editor.toPlainText() == source
    dialog.apply_pending()
    assert editor.toPlainText().count('href="/old"') == 1
    assert '<em>Second</em>' in editor.toPlainText()
    editor.undo()
    assert editor.toPlainText() == source
    dialog.refresh()
    dialog.jump()
    assert editor.textCursor().position() == 2  # One astral character before the first link.
    calls: list[str] = []
    monkeypatch.setattr("dialogs.link_dialogs.QDesktopServices.openUrl", lambda url: calls.append(url.toString()) or True)
    dialog.open_url()
    assert not calls  # Relative URL has no trustworthy browser base.
    editor.setPlainText('<a href="javascript:alert(1)">x</a><a href="//other.test">y</a>')
    dialog.refresh()
    dialog.open_url()
    assert not calls
    item = dialog.tree.topLevelItem(1)
    assert item is not None
    dialog.tree.setCurrentItem(item)
    dialog.open_url()
    assert calls == ["https://other.test"]


def test_manager_rejects_stale_preview_and_invalidates_changed_fields(app: QApplication) -> None:
    editor = TextEditor()
    editor.setPlainText('<a href="/old">text</a>')
    dialog = LinkManagerDialog(LinkDocumentSession(editor, lambda: True), POLICY, lambda key: key, editor)
    dialog.href.setText("/new")
    dialog.prepare_edit()
    assert dialog.pending is not None
    dialog.rel.setText("ugc")
    assert dialog.pending is None
    dialog.prepare_edit()
    editor.insertPlainText("changed")
    before = editor.toPlainText()
    dialog.apply_pending()
    assert editor.toPlainText() == before
    assert dialog.error.text()


def test_main_menu_settings_persist_and_cancel_is_non_destructive(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.editor.setPlainText("plain text")
    window._set_edit_mode(EditMode.HTML)
    controller = window.links_controller

    def accept_settings(dialog: LinkSettingsDialog) -> QDialog.DialogCode:
        dialog.domains.setPlainText("example.com")
        dialog.subdomains.setChecked(True)
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LinkSettingsDialog, "exec", accept_settings)
    controller.settings()
    assert window.settings_manager.load().link_site_domains == ("example.com",)
    assert window.link_include_subdomains
    window._save_settings()
    assert window.settings_manager.load().link_include_subdomains
    window.set_language("en")
    assert controller.menu.title() == "Links"
    monkeypatch.setattr(LinkCreateDialog, "exec", lambda dialog: QDialog.DialogCode.Rejected)
    before = window.editor.toPlainText()
    controller.create()
    assert window.editor.toPlainText() == before
    window.editor.document().setModified(False)
    window.close()


def test_options_dialog_does_not_reset_link_settings(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.link_site_domains = ("example.com",)
    window.link_include_subdomains = True
    monkeypatch.setattr(OptionsDialog, "exec", lambda dialog: QDialog.DialogCode.Accepted)
    window.show_options_dialog()
    assert window.settings_manager.load().link_site_domains == ("example.com",)
    assert window.settings_manager.load().link_include_subdomains
    window.close()


def test_settings_save_failure_keeps_previous_settings(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.link_site_domains = ("example.com",)
    window._save_settings()
    before = window.settings_manager.settings_path.read_bytes()

    def accept_settings(dialog: LinkSettingsDialog) -> QDialog.DialogCode:
        dialog.domains.setPlainText("new.test")
        dialog.accept()
        return QDialog.DialogCode.Accepted

    def fail_save(**kwargs: object) -> None:
        raise OSError("simulated disk error")

    warnings: list[object] = []
    with monkeypatch.context() as patch:
        patch.setattr(LinkSettingsDialog, "exec", accept_settings)
        patch.setattr(window.settings_manager, "save", fail_save)
        patch.setattr("dialogs.link_controller.QMessageBox.warning", lambda *args: warnings.append(args))
        window.links_controller.settings()
    assert warnings
    assert window.link_site_domains == ("example.com",)
    assert window.settings_manager.settings_path.read_bytes() == before
    window.close()


def test_repeated_cancelled_dialogs_are_released(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window._set_edit_mode(EditMode.HTML)
    monkeypatch.setattr(LinkCreateDialog, "exec", lambda dialog: QDialog.DialogCode.Rejected)
    for _ in range(5):
        window.links_controller.create()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not window.findChildren(LinkCreateDialog)
    window.close()


def test_controller_bulk_applies_once_and_rejects_changes_during_review(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window._set_edit_mode(EditMode.HTML)
    window.link_site_domains = ("example.com",)
    source = '<a href="https://other.test">x</a>'
    window.editor.setPlainText(source)
    monkeypatch.setattr(LinkPlanDialog, "exec", lambda dialog: QDialog.DialogCode.Accepted)
    window.links_controller.bulk()
    assert 'rel="noopener noreferrer"' in window.editor.toPlainText()
    window.editor.undo()
    assert window.editor.toPlainText() == source

    def mutate(dialog: LinkPlanDialog) -> QDialog.DialogCode:
        window.editor.insertPlainText("changed")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LinkPlanDialog, "exec", mutate)
    window.links_controller.bulk()
    assert 'rel="noopener noreferrer"' not in window.editor.toPlainText()
    window.editor.document().setModified(False)
    window.close()


def test_controller_create_uses_original_selected_range(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window._set_edit_mode(EditMode.HTML)
    window.link_site_domains = ("example.com",)
    window.editor.setPlainText("😀text after")
    cursor = window.editor.textCursor()
    cursor.setPosition(2)
    cursor.setPosition(6, QTextCursor.MoveMode.KeepAnchor)
    window.editor.setTextCursor(cursor)

    def accept_create(dialog: LinkCreateDialog) -> QDialog.DialogCode:
        dialog.href.setText("https://example.com/p")
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LinkCreateDialog, "exec", accept_create)
    window.links_controller.create()
    assert window.editor.toPlainText() == '😀<a href="https://example.com/p">text</a> after'
    window.editor.undo()
    assert window.editor.toPlainText() == "😀text after"
    window.editor.document().setModified(False)
    window.close()
