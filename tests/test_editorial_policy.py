"""記事用の挿入辞書、任意の方針診断、WordPress HTMLの置換を確認する。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from editor.edit_mode import EditMode
from editor.tag_insert import editorial_style_snippets, tag_snippet_groups
from main import MainWindow
from search.editorial_policy_lint import (
    POLICY_DIRECTIVE,
    ROLE_PALETTE,
    lint_editorial_policy,
)


def test_editorial_policy_is_opt_in_and_ignores_code_examples() -> None:
    """明示的に有効化した記事に限り、コード例を除いて方針を確認する。"""
    example = "### Example\n@@@END\n<h3>Example</h3>\n"
    assert not lint_editorial_policy(example, markdown=True)
    assert not lint_editorial_policy("~~~\n" + POLICY_DIRECTIVE + "\n~~~\n" + example, markdown=True)
    document = (
        f"{POLICY_DIRECTIVE}\n~~~markdown\n{example}~~~\n"
        "<pre>\n@@@END\n### Literal\n</pre>\n"
        "<!--\n@@@END\n### Comment\n-->\n"
        "### Review\n@@@\n@@@INFO\ntext\n@@@END\n@@@TOC\n"
        "@@@MISSING\n@@@END\n@@@WARNING\n"
    )
    messages = lint_editorial_policy(document.replace("\n", "\r\n"), markdown=True)
    assert [(message.message_key, document.splitlines()[message.line_number - 1]) for message in messages] == [
        ("editorial_policy.heading3", "### Review"),
        ("editorial_policy.unknown_marker", "@@@TOC"),
        ("editorial_policy.unknown_marker", "@@@MISSING"),
        ("editorial_policy.unexpected_end", "@@@END"),
        ("editorial_policy.unclosed_marker", "@@@WARNING"),
    ]
    assert all(message.severity == "info" for message in messages)


def test_editorial_palette_snippets_match_linter() -> None:
    """配色テンプレートの6役割が添付方針と一致し、正常な下線を許容する。"""
    snippets = {snippet.label_key: snippet for snippet in editorial_style_snippets()}
    for role, (foreground, background) in ROLE_PALETTE.items():
        snippet = snippets[f"tag.markdown.policy.style_{role}"]
        markup, _ = snippet.render("example")
        assert foreground in markup and background in markup
        assert not lint_editorial_policy(f"{POLICY_DIRECTIVE}\n{markup}", markdown=False)
    wrong_pair = f'{POLICY_DIRECTIVE}\n<u style="color: #705000; background-color: #FDE8EC;">text</u>'
    issue, = lint_editorial_policy(wrong_pair, markdown=False)
    assert issue.values == {"property": "background-color", "actual": "#FDE8EC", "expected": "#FFF3B0"}


def test_wordpress_policy_lint_and_replacement_menu(tmp_path: Path, monkeypatch) -> None:
    """実際のWordPress HTMLタブで表示し、置換欄から正規表現置換に使う。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "config.json", unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    source = (
        f"{POLICY_DIRECTIVE}\n<!-- wp:heading {{\"level\":3}} -->\n"
        '<h3 class="wp-block-heading">Example</h3>\n<!-- /wp:heading -->'
    )
    window.editor.setPlainText(source)
    window._set_current_file_state(tmp_path / "article.wp_html")
    window.run_grammar_check()
    assert not window.editor.grammar_issue_lines
    result = window._load_current_grammar_lint_result()
    assert result is not None and len(result.rows) == 1
    assert result.rows[0][0] == 3 and "<h3>" in result.rows[0][1]
    monkeypatch.setattr(QMessageBox, "question", lambda *_: (_ for _ in ()).throw(AssertionError("policy save prompt")))
    assert window._confirm_save_after_grammar_check(source)
    window.show_find_replace_dialog()
    dialog = window.find_replace_dialog
    assert dialog is not None
    assert not dialog.editorial_replacement_button.isHidden()
    menu = dialog.editorial_replacement_button.menu()
    assert menu is not None and len(menu.actions()) == 11
    dialog.set_find_text("Example")
    dialog.regular_expression_check_box.setChecked(True)
    menu.actions()[0].trigger()
    replacement = dialog.replace_text_edit.text()
    assert r"\g<0>" in replacement
    assert window.editor.toPlainText() == source
    window.replace_all("Example", replacement, dialog.current_search_options())
    assert '<strong style="color: #244B35; background-color: #EDF9ED;">Example</strong>' in window.editor.toPlainText()
    window._set_edit_mode(EditMode.MARKDOWN)
    assert dialog.editorial_replacement_button.isHidden()
    window.close()


def test_markdown_policy_snippets_include_marker_and_checklist() -> None:
    """有効化コメント、チェックリストと対になる目印を辞書から読める。"""
    forms = {snippet.label_key: snippet for snippet in tag_snippet_groups()[1].snippets}
    assert POLICY_DIRECTIVE in forms["tag.markdown.policy.enable"].template
    text, _ = forms["tag.markdown.policy.marker_warning"].render("warning text")
    assert text.startswith('\n@@@WARNING(style="color:#A51D32;')
    assert text.endswith('\nwarning text\n@@@END\n')
    assert forms["tag.markdown.policy.checklist"].template.count("- [ ]") == 10
