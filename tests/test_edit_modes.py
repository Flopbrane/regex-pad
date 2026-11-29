"""タブ別モードとJavaScriptの文書操作を確認する。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from editor.dictionary_edit_service import DictionaryEditService
from editor.edit_mode import EditMode, resolve_edit_mode
from editor.javascript_syntax import JavaScriptState, javascript_spans
from main import MainWindow


@pytest.fixture
def window(tmp_path: Path) -> Iterator[MainWindow]:
    """設定と自動保存を隔離したメインウインドウを作る。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    yield MainWindow(
        settings_path=tmp_path / "config.json", unsaved_backup_path=tmp_path / "autosave.json",
        restore_unsaved_backup=False,
    )


@pytest.mark.parametrize(("name", "mode"), [
    ("sample.wp_html", EditMode.WORDPRESS), ("sample.wp.html", EditMode.WORDPRESS),
    ("sample.HTML", EditMode.HTML), ("sample.css", EditMode.CSS), ("sample.md", EditMode.MARKDOWN),
    ("sample.mjs", EditMode.JAVASCRIPT), ("sample.cjs", EditMode.JAVASCRIPT), ("sample.txt", EditMode.TEXT),
])
def test_edit_mode_follows_file_extension(name: str, mode: EditMode) -> None:
    """複合拡張子と大文字を含めて自動判定する。"""
    assert resolve_edit_mode(EditMode.AUTO, Path(name)) is mode
    assert resolve_edit_mode(EditMode.HTML, Path(name)) is EditMode.HTML


def test_highlighter_tracks_strings_comments_and_numeric_literals() -> None:
    """文字列や複数行コメント内をキーワードとして扱わない。"""
    line = 'const value = "if"; /* function'
    spans, state = javascript_spans(line)
    assert [(line[start:end], kind) for start, end, kind in spans] == [
        ("const", "keyword"), ('"if"', "string"), ("/* function", "comment"),
    ]
    assert state is JavaScriptState.COMMENT
    line = "return */ let n = 0xFF + .5; true"
    spans, state = javascript_spans(line, state)
    assert [(line[start:end], kind) for start, end, kind in spans] == [
        ("return */", "comment"), ("let", "keyword"), ("0xFF", "number"),
        (".5", "number"), ("true", "literal"),
    ]
    assert state is JavaScriptState.NORMAL
    spans, state = javascript_spans("const part = 'one" + "\\")
    assert state is JavaScriptState.SINGLE
    line = "function'; return null;"
    spans, state = javascript_spans(line, state)
    assert [(line[start:end], kind) for start, end, kind in spans] == [
        ("function'", "string"), ("return", "keyword"), ("null", "literal"),
    ]
    assert state is JavaScriptState.NORMAL


def test_tab_mode_changes_keep_other_tabs_and_edits(window: MainWindow) -> None:
    """手動指定と自動判定が別タブやUndo履歴に影響しないことを確認する。"""
    wordpress = window.editor
    wordpress.setPlainText("<!-- wp:paragraph -->\n<p>本文</p>\n<!-- /wp:paragraph -->")
    script = window.create_editor_tab('const s = "😀"; let n = 7;', Path("sample.js"))
    assert window.edit_mode_button.text() == "自動：JavaScript"
    assert script.html_highlighter.javascript
    assert wordpress.html_highlighter.enabled
    block_layout = script.document().firstBlock().layout()
    assert block_layout is not None
    expected = len('const s = "😀"; '.encode("utf-16-le")) // 2
    assert any(item.start == expected and item.length == 3 for item in block_layout.formats())
    assert window._tag_groups_for_active_mode()[0].label_key == "tag.group.javascript"
    window.run_grammar_check()
    assert window.statusBar().currentMessage() == window.translator.text("edit_mode.lint_unavailable")
    script.moveCursor(QTextCursor.MoveOperation.End)
    script.insertPlainText("\n")
    window.edit_mode_actions[EditMode.CSS].trigger()
    assert window.edit_mode_button.text() == "CSS"
    assert script.html_highlighter.stylesheet and not script.html_highlighter.javascript
    assert script.document().isUndoAvailable()
    script.undo()
    assert script.toPlainText() == 'const s = "😀"; let n = 7;'
    window.tab_widget.setCurrentIndex(0)
    assert window.edit_mode_button.text() == "自動：WordPress HTML"
    window.tab_widget.setCurrentIndex(1)
    assert window.edit_mode_actions[EditMode.CSS].isChecked()


def test_save_as_updates_automatic_mode_and_keeps_manual_mode(
    window: MainWindow, tmp_path: Path,
) -> None:
    """別形式への保存で、自動モードだけが再判定される。"""
    window.editor.setPlainText("const n = 1;")
    assert window._save_to_path(tmp_path / "article.js")
    assert window._active_edit_mode() is EditMode.JAVASCRIPT
    window.edit_mode_actions[EditMode.TEXT].trigger()
    assert window._save_to_path(tmp_path / "article.css")
    assert window._active_edit_mode() is EditMode.TEXT
    window.edit_mode_actions[EditMode.AUTO].trigger()
    assert window._active_edit_mode() is EditMode.CSS
    assert any(issue.message_key == "css_lint.missing_unit" for issue in window._lint_document("p { font-size:20; }"))


def test_javascript_user_dictionary_uses_existing_editor(window: MainWindow, tmp_path: Path) -> None:
    """JavaScript用のユーザー定型文を既存の辞書編集経路から使える。"""
    service = DictionaryEditService(tmp_path / "user_dictionaries")
    javascript = [{"label": "自分の定型文", "hint": "定数を追加", "template": "const {cursor} = 1;"}]
    window._dictionary_saved(service.save("javascript_dict.json", javascript))
    window.edit_mode_actions[EditMode.JAVASCRIPT].trigger()
    (group,) = window._tag_groups_for_active_mode()
    (snippet,) = group.snippets
    assert snippet.label == "自分の定型文"
    assert snippet.hint == "定数を追加"
    window.insert_tag_snippet(snippet)
    assert window.editor.toPlainText() == "const  = 1;"
    assert window.editor.textCursor().position() == len("const ")
