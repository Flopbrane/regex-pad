"""Link rules: broken/fixed/control cases, with no network or source changes."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialog

from dialogs.link_dialogs import LinkSettingsDialog
from editor.edit_mode import EditMode
from links.classifier import SiteDomainPolicy, classify_link
from localization.translator import Translator
from main import MainWindow
from search.link_lint import lint_links
from settings.settings_manager import EditorSettings, SettingsManager

POLICY = SiteDomainPolicy(("example.com",))


@pytest.fixture
def app() -> QApplication:
    instance = QApplication.instance() or QApplication([])
    assert isinstance(instance, QApplication)
    return instance


@pytest.mark.parametrize("attribute", ["target", "rel"])
@pytest.mark.parametrize("separator", [" ", "\n    "])
def test_duplicate_attribute_broken_fixed_control(attribute: str, separator: str) -> None:
    broken = f'<p><a href="/p" {attribute}="one"{separator}{attribute.upper()}="two">x</a></p>'
    messages = lint_links(broken, POLICY)
    assert len(messages) == 1
    assert messages[0].severity == "error"
    assert messages[0].diagnostic_kind == "link_syntax"
    assert messages[0].line_number == (2 if "\n" in separator else 1)
    fixed = f'<p><a href="/p" {attribute}="one">x</a></p>'
    assert not lint_links(fixed, POLICY)
    assert not lint_links('<p><a href="/p">x</a></p>', POLICY)


def test_external_recommendations_are_not_syntax_errors_and_target_is_opt_in() -> None:
    source = '<a href="https://other.test">x</a>'
    messages = lint_links(source, POLICY)
    assert [message.message_key for message in messages] == ["link_lint.external_noopener"]
    messages = lint_links(source, POLICY, warn_missing_target=True)
    assert {message.severity for message in messages} == {"warning", "info"}
    assert all(message.diagnostic_kind == "link_policy" for message in messages)
    fixed = '<a href="https://other.test" target="_blank" rel="ugc NOOPENER noreferrer">x</a>'
    assert not lint_links(fixed, POLICY, warn_missing_target=True)
    # Explicit same-tab/named targets are deliberate choices, not missing values.
    assert not lint_links('<a href="https://other.test" target="_self" rel="noopener">x</a>',
                          POLICY, warn_missing_target=True)


@pytest.mark.parametrize("href", ["https://example.com", "/p", "mailto:x@y.test", "tel:123", "javascript:alert(1)"])
def test_non_external_links_do_not_get_external_recommendations(href: str) -> None:
    assert not lint_links(f'<a href="{href}">x</a>', POLICY, warn_missing_target=True)


def test_no_own_site_setting_does_not_guess_external_policy() -> None:
    source = '<a href="https://example.com">x</a>'
    assert not lint_links(source, warn_missing_target=True)
    assert not lint_links(source, SiteDomainPolicy(), warn_missing_target=True)


@pytest.mark.parametrize("destination", ['<h2 id="point">Title</h2>', '<a name="point"></a>'])
def test_fragment_broken_fixed_and_legacy_anchor(destination: str) -> None:
    source = '<a href="#point" target="_blank">x</a>'
    messages = lint_links(source, POLICY)
    assert {message.message_key for message in messages} == {"link_lint.fragment_blank", "link_lint.missing_anchor"}
    assert all(message.severity == "warning" for message in messages)
    assert not lint_links('<a href="#point">x</a>' + destination, POLICY)


def test_percent_encoded_fragment_and_text_fragments() -> None:
    source = '<a href="#part%201">x</a><h2 id="part 1">t</h2>'
    assert not lint_links(source)
    assert not lint_links('<a href="#">Top</a><a href="#:~:text=hello">Text</a>')
    assert not lint_links('<a href="#id:~:text=hello">Text</a><h2 id="id">Title</h2>')


def test_escaped_code_comments_and_raw_text_do_not_create_links_or_ids() -> None:
    source = ('<!-- <a href="#missing" target="_blank">x</a> -->'
              '<pre><code>&lt;a href="#missing" target="_blank"&gt;x&lt;/a&gt;</code></pre>'
              '<textarea><a href="#missing">x</a><h2 id="real">T</h2></textarea>'
              '<script>"<h2 id=\'real\'>T</h2>"</script><a href="#real">x</a>')
    messages = lint_links(source)
    assert len(messages) == 1 and messages[0].message_key == "link_lint.missing_anchor"


def test_wordpress_boundaries_and_neighboring_blocks_are_preserved() -> None:
    source = ('<!-- wp:paragraph -->\n<p><a href="#missing">x</a></p>\n<!-- /wp:paragraph -->\n'
              '<!-- wp:heading -->\n<h2 id="existing">Title</h2>\n<!-- /wp:heading -->')
    before = source.encode("utf-8")
    messages = lint_links(source)
    assert len(messages) == 1 and messages[0].line_number == 2
    assert source.encode("utf-8") == before
    assert not lint_links(source.replace("#missing", "#existing"))


def test_ambiguous_html_does_not_cascade_policy_diagnostics() -> None:
    assert not lint_links('<a href="#missing">unclosed', POLICY)
    messages = lint_links('<a href="#missing" target="_blank" target="_self">x</a>', POLICY)
    assert len(messages) == 1 and messages[0].diagnostic_kind == "link_syntax"


def test_target_warning_setting_round_trip_and_old_default(tmp_path: Path) -> None:
    manager = SettingsManager(tmp_path / "settings.json")
    assert not manager.load().link_warn_external_target
    manager.save(**asdict(EditorSettings(link_warn_external_target=True)))
    assert manager.load().link_warn_external_target


def test_main_lint_is_offline_read_only_and_obeys_settings(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_request(*args: object, **kwargs: object) -> None:
        pytest.fail("Grammar checks must not start network requests")

    monkeypatch.setattr("dialogs.link_checker.QNetworkAccessManager.head", unexpected_request)
    monkeypatch.setattr("dialogs.link_checker.QNetworkAccessManager.get", unexpected_request)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window._set_edit_mode(EditMode.HTML)
    window.link_site_domains = ("example.com",)
    window.link_warn_external_target = True
    source = '<p><a href="https://other.test">x</a></p>'
    window.editor.setPlainText(source)
    window.editor.document().setModified(False)
    messages = window._lint_document(source)
    assert any(message.message_key == "link_lint.external_target" for message in messages)
    assert window.editor.toPlainText() == source and not window.editor.document().isModified()
    assert not window.editor.document().isUndoAvailable()
    # Markdown source is not interpreted as literal HTML for the new link rules.
    assert not any(message.message_key.startswith("link_lint.")
                   for message in window._lint_source_for_mode(source, EditMode.MARKDOWN))
    window.close()


def test_warning_option_is_connected_to_settings_ui(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")

    def accept(dialog: LinkSettingsDialog) -> QDialog.DialogCode:
        dialog.domains.setPlainText("example.com")
        dialog.warn_target.setChecked(True)
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LinkSettingsDialog, "exec", accept)
    window.links_controller.settings()
    assert window.link_warn_external_target and window.settings_manager.load().link_warn_external_target
    window.close()


def test_wordpress_boundary_diagnostics_take_priority_over_link_recommendations(
    app: QApplication, tmp_path: Path,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.link_site_domains = ("example.com",)
    window.link_warn_external_target = True
    source = '<!-- wp:paragraph --><p><a href="https://other.test">x</a></p>'
    messages = window._lint_source_for_mode(source, EditMode.WORDPRESS)
    assert any(message.message_key == "html_typo_lint.missing_wordpress_closing_block" for message in messages)
    assert not any(message.message_key.startswith("link_lint.") for message in messages)
    window.close()


def test_main_lint_recovers_links_after_an_unclosed_attribute_quote(
    app: QApplication, tmp_path: Path,
) -> None:
    window = MainWindow(settings_path=tmp_path / "settings.json")
    source = (
        '<div style="color: red;>\n'
        '<a href="#missing">link</a>\n'
        '<a href="/" target="_blank" target="_self">duplicate</a>\n'
        '</div>'
    )
    window.editor.setPlainText(source)
    window.editor.document().setModified(False)

    messages = window._lint_source_for_mode(source, EditMode.HTML)
    assert [(message.line_number, message.message_key) for message in messages] == [
        (1, "html_typo_lint.unclosed_attribute_quote"),
        (3, "html_typo_lint.duplicate_html_attribute"),
        (2, "link_lint.missing_anchor"),
    ]
    for language, position in (("ja", "1行目の24列目"), ("en", "line 1, column 24")):
        window.translator = Translator(Path("resources"), language)
        assert position in window._grammar_lint_message_text(messages[0])
    assert window.editor.toPlainText() == source
    assert not window.editor.document().isModified()
    window.close()


@pytest.mark.parametrize("language", ["ja", "en"])
def test_link_messages_format_in_both_languages(language: str) -> None:
    translator = Translator(Path("resources"), language)
    messages = lint_links('<a href="#missing" target="_blank">x</a>'
                          '<a href="https://other.test">y</a>'
                          '<a href="/p" rel="x" rel="y">z</a>', POLICY, warn_missing_target=True)
    for message in messages:
        rendered = translator.text(message.message_key, **(message.values or {}))
        assert rendered != message.message_key
        assert "{" not in rendered
        assert translator.text("grammar_check.kind." + str(message.diagnostic_kind)).startswith("[")


def test_portable_classification_contract() -> None:
    data = json.loads(Path("tests/data/link_classification_contract.json").read_text(encoding="utf-8"))
    for case in data["cases"]:
        policy = SiteDomainPolicy(tuple(case["domains"]), case.get("include_subdomains", False))
        result = classify_link(case["href"], policy)
        assert result.kind.value == case["kind"], case
        assert result.href == case["href"]
