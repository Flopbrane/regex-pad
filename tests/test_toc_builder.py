"""目次生成時のID整合性、選択範囲、Undoを検証する。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from dialogs.toc_dialog import TocDialog
from editor.edit_mode import EditMode
from editor.heading_outline import parse_headings
from editor.toc_builder import TocError, TocPlan, build_toc_plan
from main import MainWindow
from search.html_typo_lint import lint_html_typos


def apply(source: str, plan: TocPlan) -> str:
    """計画を純粋な文字列操作で検査する。"""
    for edit in plan.edits:
        source = source[:edit.start] + edit.replacement + source[edit.end:]
    return source


def test_wordpress_toc_links_match_html_ids_and_block_anchors() -> None:
    """既存IDを再利用し、新規IDはGutenbergコメントにも記録する。"""
    source = (
        '<!-- wp:paragraph --><p>導入</p><!-- /wp:paragraph -->\n'
        '<!-- wp:heading --><h2 class="wp-block-heading">1. 概要</h2><!-- /wp:heading -->\n'
        '<!-- wp:heading {"level":3,"anchor":"known"} -->\n'
        '<h3 id="known" class="wp-block-heading">1-1. 詳細</h3>\n<!-- /wp:heading -->\n'
        '<!-- wp:heading --><h2>まとめ</h2><!-- /wp:heading -->'
    )
    headings = parse_headings(source, EditMode.WORDPRESS)
    result = apply(source, build_toc_plan(source, headings, [0, 1, 2], EditMode.WORDPRESS, "auto"))
    assert '<a href="#toc-1">1. 概要</a>' in result
    assert '<a href="#known">1-1. 詳細</a>' in result
    assert '<a href="#toc-2">まとめ</a>' in result
    assert '<h2 class="wp-block-heading" id="toc-1">' in result
    assert '<!-- wp:heading {"anchor":"toc-1"} -->' in result
    assert '<!-- wp:heading {"level":3,"anchor":"known"} -->' in result
    assert result.count('class="regex-pad-toc"') == 1
    assert result.index('<nav class="regex-pad-toc"') < result.index('>1. 概要</h2>')
    assert "<ul>" not in result and "<li>" not in result
    assert result.count('<span style="display: block; padding-left:') == 3
    assert not [issue for issue in lint_html_typos(result) if issue.severity.lower() == "error"]
    with pytest.raises(TocError, match="既存の Regex-Pad 目次"):
        build_toc_plan(result, parse_headings(result, EditMode.WORDPRESS), [0], EditMode.WORDPRESS, "auto")


def test_toc_skips_unchecked_heading_and_escapes_text() -> None:
    """選択していない見出しを編集せず、表示テキストをHTMLとしてエスケープする。"""
    source = '<h1>タイトル</h1>\n<p>導入</p>\n<h2>A &amp; B</h2>\n<h2>除外</h2>'
    headings = parse_headings(source, EditMode.HTML)
    result = apply(source, build_toc_plan(source, headings, [1], EditMode.HTML, "auto"))
    assert '<a href="#toc-1">A &amp; B</a>' in result
    assert '<h2 id="toc-1">A &amp; B</h2>' in result
    assert '<h2>除外</h2>' in result
    assert result.index('<p>導入</p>') < result.index('<nav class="regex-pad-toc"')


def test_data_id_is_not_treated_as_heading_id() -> None:
    """data-id 属性を既存のアンカーIDと誤認しない。"""
    source = '<h2 data-id="internal">概要</h2>'
    headings = parse_headings(source, EditMode.HTML)
    assert headings[0].anchor_id is None
    result = apply(source, build_toc_plan(source, headings, [0], EditMode.HTML, "auto"))
    assert '<h2 data-id="internal" id="toc-1">概要</h2>' in result


def test_existing_html_id_and_block_anchor_are_completed_without_changing_title() -> None:
    """WordPress側だけにanchorがある場合もHTML側だけにidがある場合も補う。"""
    source = (
        '<!-- wp:heading {"anchor":"existing"} -->\n<h2>先頭😀</h2>\n<!-- /wp:heading -->\n'
        '<!-- wp:heading -->\n<h2 id="other">次</h2>\n<!-- /wp:heading -->'
    )
    headings = parse_headings(source, EditMode.WORDPRESS)
    result = apply(source, build_toc_plan(source, headings, [0, 1], EditMode.WORDPRESS, "auto"))
    assert '<h2 id="existing">先頭😀</h2>' in result
    assert '<!-- wp:heading {"anchor":"other"} -->' in result
    assert '<h2 id="other">次</h2>' in result


def test_existing_japanese_id_is_reused() -> None:
    """既存の日本語アンカーを別IDへ書き換えずに目次へ使う。"""
    source = '<h2 id="概要">概要</h2>'
    result = apply(source, build_toc_plan(
        source, parse_headings(source, EditMode.HTML), [0], EditMode.HTML, "auto",
    ))
    assert '<a href="#概要">概要</a>' in result
    assert result.count('id="概要"') == 1


def test_quoted_angle_bracket_in_heading_attribute_is_refused() -> None:
    """属性値の > をタグ終端と取り違えてIDを差し込まない。"""
    source = '<h2 title="a>b">概要</h2>'
    with pytest.raises(TocError, match="引用符付き"):
        build_toc_plan(source, parse_headings(source, EditMode.HTML), [0], EditMode.HTML, "auto")


@pytest.mark.parametrize("source", [
    '<!-- wp:heading {"anchor":"one"} --><h2 id="two">A</h2><!-- /wp:heading -->',
    '<!-- wp:heading --><h2 id="same">A</h2><!-- /wp:heading -->\n<div id="same"></div>',
    '<!-- wp:heading --><h2>A</h2><!-- /wp:heading -->\n<!-- wp:heading --><h2>B</h2><!-- /wp:heading -->',
])
def test_toc_refuses_conflicting_or_invalid_selection(source: str) -> None:
    """既存の不整合・重複・空選択では原稿の編集計画を作らない。"""
    headings = parse_headings(source, EditMode.WORDPRESS)
    with pytest.raises(TocError):
        build_toc_plan(source, headings, [], EditMode.WORDPRESS, "auto")
    if 'id="' in source:
        with pytest.raises(TocError):
            build_toc_plan(source, headings, [0], EditMode.WORDPRESS, "auto")


def test_dialog_apply_is_one_undo_and_redo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ダイアログで確認した変更を一度に適用してUndo/Redoする。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    source = '<!-- wp:heading --><h2>概要</h2><!-- /wp:heading -->\n\n'
    window.editor.setPlainText(source)
    cursor = window.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    window.editor.setTextCursor(cursor)
    window.editor.document().setModified(False)
    monkeypatch.setattr("dialogs.toc_dialog.TocDialog.exec", lambda dialog: QDialog.DialogCode.Accepted)
    window.show_toc_dialog()
    changed = window.editor.toPlainText()
    assert changed != source and 'href="#toc-1"' in changed
    assert changed.index('<h2') < changed.index('regex-pad-toc')
    window.editor.undo()
    assert window.editor.toPlainText() == source
    window.editor.redo()
    assert window.editor.toPlainText() == changed
    window.editor.document().setModified(False)
    window.close()


def test_dialog_excludes_heading_and_recomputes_hierarchy(tmp_path: Path) -> None:
    """掲載見出しと階層方式を確認画面で変更できる。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    source = '<h2>1. 概要</h2>\n<h2>1-1. 詳細</h2>\n<h2>除外</h2>'
    parent = QWidget()
    dialog = TocDialog(source, parse_headings(source, EditMode.HTML), EditMode.HTML,
                       "auto", lambda key: key, parent)
    third = dialog.tree.topLevelItem(2)
    assert third is not None
    third.setCheckState(0, Qt.CheckState.Unchecked)
    assert dialog.plan is not None
    assert len(dialog.plan.anchors) == 2 and "除外" not in dialog.preview.toPlainText()
    dialog.hierarchy_choice.setCurrentIndex(dialog.hierarchy_choice.findData("level"))
    assert dialog.plan is not None and dialog.plan.preview.count("<span style=") == 2
    dialog.close()


def test_dialog_keeps_heading_order_when_caller_changes_list() -> None:
    """The review dialog keeps its own ordered heading snapshot."""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    source = "<h2>First</h2>\n<h2>Second</h2>"
    headings = parse_headings(source, EditMode.HTML)
    parent = QWidget()
    dialog = TocDialog(source, headings, EditMode.HTML, "auto", lambda key: key, parent)
    headings.reverse()
    assert [heading.title for heading in dialog.headings] == ["First", "Second"]
    dialog.update_preview()
    assert dialog.plan is not None
    assert [title for title, _anchor in dialog.plan.anchors] == ["First", "Second"]
    dialog.close()


def test_toc_inserts_at_selected_blank_line_and_rejects_block_interior() -> None:
    source = (
        '<!-- wp:paragraph --><p>Intro</p><!-- /wp:paragraph -->\n'
        '\n'
        '<!-- wp:heading --><h2>First</h2><!-- /wp:heading -->\n'
    )
    position = source.index("\n\n") + 1
    plan = build_toc_plan(source, parse_headings(source, EditMode.WORDPRESS),
                          [0], EditMode.WORDPRESS, "auto", position)
    result = apply(source, plan)
    assert result.index("<!-- /wp:paragraph -->") < result.index('class="regex-pad-toc"')
    assert result.index('class="regex-pad-toc"') < result.index("<h2")

    inside = '<!-- wp:paragraph -->\n\n<p>Text</p>\n<!-- /wp:paragraph -->\n<h2>First</h2>'
    with pytest.raises(TocError, match="ブロック内"):
        build_toc_plan(inside, parse_headings(inside, EditMode.WORDPRESS),
                       [0], EditMode.WORDPRESS, "auto", inside.index("\n\n") + 1)


def test_toc_requires_cursor_on_blank_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    source = "<h2>First</h2>\n\n<h2>Second</h2>"
    window.editor.setPlainText(source)
    window._set_edit_mode(EditMode.HTML)
    calls = []
    monkeypatch.setattr(TocDialog, "exec", lambda dialog: calls.append(dialog) or QDialog.DialogCode.Rejected)
    window.show_toc_dialog()
    assert not calls
    cursor = window.editor.textCursor()
    cursor.setPosition(source.index("\n\n") + 1)
    window.editor.setTextCursor(cursor)
    window.show_toc_dialog()
    assert len(calls) == 1
    assert calls[0].plan is not None
    assert next(edit.start for edit in calls[0].plan.edits
                if "regex-pad-toc" in edit.replacement) == source.index("\n\n") + 1
    window.editor.document().setModified(False)
    window.close()


def test_toc_rejects_document_changed_during_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """確認画面の間に本文が変化した場合は古い位置に書き込まない。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.editor.setPlainText('\n<h2>概要</h2>')
    window._set_edit_mode(EditMode.HTML)

    def edit_during_dialog(_dialog: TocDialog) -> QDialog.DialogCode:
        window.editor.insertPlainText("変更")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(TocDialog, "exec", edit_during_dialog)
    window.show_toc_dialog()
    assert "regex-pad-toc" not in window.editor.toPlainText()
    window.editor.document().setModified(False)
    window.close()


def test_toc_heading_ids_colors_and_manual_depths() -> None:
    source = (
        '<!-- wp:heading --><h2>概要 &amp; 手順</h2><!-- /wp:heading -->\n'
        '<!-- wp:heading --><h2>概要 &amp; 手順</h2><!-- /wp:heading -->\n'
        '<!-- wp:heading --><h2>まとめ</h2><!-- /wp:heading -->\n'
        '<div id="toc-概要-手順"></div>\n'
    )
    headings = parse_headings(source, EditMode.WORDPRESS)
    plan = build_toc_plan(
        source, headings, [0, 1, 2], EditMode.WORDPRESS, "auto",
        id_mode="heading", colors={"background": "#EDF9ED", "text": "#24445C", "link": "#0055AA"},
        manual_depths={0: 1, 1: 2, 2: 1},
    )
    result = apply(source, plan)
    assert [anchor for _, anchor in plan.anchors] == ["toc-概要-手順-2", "toc-概要-手順-3", "toc-まとめ"]
    assert 'color: #24445C; background-color: #EDF9ED;' in result
    assert result.count('style="color: #0055AA;"') == 3
    assert result.count('padding-left: 1.5em;') == 1
    assert "<li>" not in result
    for _, anchor in plan.anchors:
        assert f'href="#{anchor}"' in result
        assert f'id="{anchor}"' in result
        assert f'"anchor":"{anchor}"' in result
    assert not [issue for issue in lint_html_typos(result) if issue.severity.lower() == "error"]


@pytest.mark.parametrize("invalid_option", ["id", "color", "depth", "index"])
def test_toc_rejects_invalid_options(invalid_option: str) -> None:
    source = "<h2>First</h2>"
    headings = parse_headings(source, EditMode.HTML)
    with pytest.raises(TocError):
        if invalid_option == "id":
            build_toc_plan(source, headings, [0], EditMode.HTML, "auto", id_mode="unknown")
        elif invalid_option == "color":
            build_toc_plan(source, headings, [0], EditMode.HTML, "auto",
                           colors={"link": 'red" onmouseover="alert(1)'})
        else:
            build_toc_plan(source, headings, [0], EditMode.HTML, "auto",
                           manual_depths={0: 7} if invalid_option == "depth" else {1: 2})


def test_dialog_options_update_preview_without_changing_source() -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    source = "<h2>First</h2>\n<h2>Second</h2>"
    parent = QWidget()
    dialog = TocDialog(source, parse_headings(source, EditMode.HTML), EditMode.HTML,
                       "auto", lambda key: key, parent)
    dialog.id_choice.setCurrentIndex(dialog.id_choice.findData("heading"))
    dialog.hierarchy_choice.setCurrentIndex(dialog.hierarchy_choice.findData("manual"))
    dialog.depth_inputs[1].setValue(2)
    dialog.colors["link"] = "#112233"
    dialog.update_preview()
    assert dialog.plan is not None
    assert dialog.plan.anchors == (("First", "toc-first"), ("Second", "toc-second"))
    assert dialog.plan.preview.count('padding-left: 1.5em;') == 1
    assert 'style="color: #112233;"' in dialog.plan.preview
    assert dialog.source == source
    dialog._reset_colors()
    assert dialog.plan is not None and 'style="color: #112233;"' not in dialog.plan.preview
    dialog.close()
