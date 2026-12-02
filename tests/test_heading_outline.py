"""見出し一覧の抽出、階層、編集追従とジャンプを確認する。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QTreeWidget, QTreeWidgetItem

from editor.edit_mode import EditMode
from editor.heading_outline import heading_depth, parse_headings
from main import MainWindow


@pytest.fixture(scope="module")
def app() -> QApplication:
    """Qtオフスクリーンで共有するアプリケーション。"""
    application = QApplication.instance() or QApplication([])
    assert isinstance(application, QApplication)
    return application


def first_heading(tree: QTreeWidget) -> QTreeWidgetItem:
    """一覧の先頭見出しが存在することを型とテストの両方で確認する。"""
    item = tree.topLevelItem(0)
    assert item is not None
    return item


def top_heading(tree: QTreeWidget, index: int) -> QTreeWidgetItem:
    """指定位置の親見出しが存在することを確認する。"""
    item = tree.topLevelItem(index)
    assert item is not None
    return item


def child_heading(item: QTreeWidgetItem) -> QTreeWidgetItem:
    """親見出しの先頭の子を取得する。"""
    child = item.child(0)
    assert child is not None
    return child


def test_markdown_numbered_headings_skip_fenced_code() -> None:
    """同じh2の章番号を別の階層として扱い、コード中は除外する。"""
    source = "## 1. 概要\n```md\n## fake\n```\n## 2. 試験\n## 2-1. 一覧\n## 2-2. 詳細\n"
    headings = parse_headings(source, EditMode.MARKDOWN)
    assert [(h.title, h.line_number) for h in headings] == [
        ("1. 概要", 1), ("2. 試験", 5), ("2-1. 一覧", 6), ("2-2. 詳細", 7),
    ]
    assert [heading_depth(h, "auto", base_level=2) for h in headings] == [1, 1, 2, 2]
    assert [heading_depth(h, "level") for h in headings] == [2, 2, 2, 2]


def test_mixed_numbered_and_plain_headings_stay_at_parent_level(
    app: QApplication, tmp_path: Path,
) -> None:
    """番号のない同階層見出しを直前の番号付き子見出しに入れない。"""
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window._set_edit_mode(EditMode.MARKDOWN)
    window.editor.setPlainText(
        "## はじめに\n## 1. 概要\n## 1-1. 詳細\n"
        "## 注意事項\n### 注意の補足\n## 2. 次章\n## 2-1. 下位\n## まとめ\n"
    )
    window.heading_outline.refresh()
    tree = window.heading_outline.tree
    for mode in ("auto", "number"):
        window.heading_outline.hierarchy.setCurrentIndex(
            window.heading_outline.hierarchy.findData(mode)
        )
        expected = ["はじめに", "1. 概要", "注意事項", "2. 次章", "まとめ"]
        if mode == "number":
            expected.insert(3, "注意の補足")
        assert [top_heading(tree, i).text(0) for i in range(tree.topLevelItemCount())] == expected
        assert first_heading(tree).childCount() == 0
        assert child_heading(top_heading(tree, 1)).text(0) == "1-1. 詳細"
        next_chapter = 4 if mode == "number" else 3
        assert child_heading(top_heading(tree, next_chapter)).text(0) == "2-1. 下位"
    window.heading_outline.hierarchy.setCurrentIndex(
        window.heading_outline.hierarchy.findData("auto")
    )
    assert child_heading(top_heading(tree, 2)).text(0) == "注意の補足"
    window.close()


def test_wordpress_mixed_headings_stay_at_parent_level(app: QApplication, tmp_path: Path) -> None:
    """wp_html でも同じh2の番号なし見出しは親階層へ戻す。"""
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.editor.setPlainText(
        "<!-- wp:heading --><h2>1. 概要</h2><!-- /wp:heading -->\n"
        "<h2>1-1. 詳細</h2>\n<h2>注意事項</h2>\n<h2>2. 次章</h2>"
    )
    window.heading_outline.refresh()
    tree = window.heading_outline.tree
    assert [top_heading(tree, i).text(0) for i in range(tree.topLevelItemCount())] == [
        "1. 概要", "注意事項", "2. 次章",
    ]
    assert child_heading(first_heading(tree)).text(0) == "1-1. 詳細"
    window.close()


def test_html_and_wordpress_headings_ignore_comments_and_scripts() -> None:
    """改行タグ、実体参照、WordPressコメントを扱い、本文外のタグは除外する。"""
    source = (
        '<!-- <h2>fake</h2> -->\n<script>"<h3>fake</h3>"</script>\n'
        '<!-- wp:heading {"anchor":"chapter-2"} -->\n'
        '<h2 id="chapter-2"\n class="wp-block-heading"><em>2-1. &amp; 基本</em></h2>\n'
        '<!-- /wp:heading -->\n<h3>次へ</h3>'
    )
    for mode in (EditMode.HTML, EditMode.WORDPRESS):
        assert [(h.title, h.line_number, h.end_line_number) for h in parse_headings(source, mode)] == [
            ("2-1. & 基本", 4, 5), ("次へ", 7, 7),
        ]
    assert parse_headings(source, EditMode.TEXT) == []


def test_outline_switches_tabs_and_jumps_without_editing(app: QApplication, tmp_path: Path) -> None:
    """タブごとに一覧を切り替え、絵文字を含む文書の見出し行へ移動する。"""
    window = MainWindow(settings_path=tmp_path / "settings.json")
    first = window.editor
    first.setPlainText("はじめに 😀\n## 1. 概要\n本文\n## 1-1. 詳細\n")
    window._set_edit_mode(EditMode.MARKDOWN)
    tree = window.heading_outline.tree
    assert tree.topLevelItemCount() == 1
    assert first_heading(tree).childCount() == 1
    first.document().setModified(False)
    item = first_heading(tree).child(0)
    assert item is not None
    tree.itemClicked.emit(item, 0)
    assert first.textCursor().blockNumber() == 3
    assert not first.document().isModified()
    second = window.create_editor_tab("<h2>Second</h2>", tmp_path / "second.html")
    assert tree.topLevelItemCount() == 1
    assert first_heading(tree).text(0) == "Second"
    window.tab_widget.setCurrentIndex(0)
    assert first_heading(tree).text(0) == "1. 概要"
    assert second.toPlainText() == "<h2>Second</h2>"
    window.close()


def test_outline_updates_on_heading_edit_and_tracks_prose_offset(
    app: QApplication, tmp_path: Path,
) -> None:
    """普通の文を追記しても行位置を保ち、見出しを書き換えれば一覧を更新する。"""
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.show()
    editor = window.editor
    window._set_edit_mode(EditMode.MARKDOWN)
    editor.setPlainText("本文\n## 見出し\n")
    tree = window.heading_outline.tree
    assert first_heading(tree).text(0) == "見出し"
    editor.setPlainText("本文\n追記\n## 新見出し\n")
    assert first_heading(tree).text(0) == "新見出し"
    tree.itemClicked.emit(first_heading(tree), 0)
    assert editor.textCursor().blockNumber() == 2
    window.close()


def test_prose_keystroke_does_not_rescan_whole_document(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """本文への通常入力で全文再解析せず、後続見出しへ正しくジャンプする。"""
    window = MainWindow(settings_path=tmp_path / "settings.json")
    window.show()
    window._set_edit_mode(EditMode.MARKDOWN)
    editor = window.editor
    editor.setPlainText("本文\n## 見出し\n")
    calls = []
    from dialogs import heading_outline_dock

    original = heading_outline_dock.parse_headings

    def track(source: str, mode: EditMode):
        calls.append(True)
        return original(source, mode)

    monkeypatch.setattr(heading_outline_dock, "parse_headings", track)
    cursor = editor.textCursor()
    cursor.setPosition(1)
    editor.setTextCursor(cursor)
    editor.insertPlainText("追")
    assert not calls
    tree = window.heading_outline.tree
    tree.itemClicked.emit(first_heading(tree), 0)
    assert editor.textCursor().blockNumber() == 1
    assert first_heading(tree).text(0) == "見出し"
    cursor.movePosition(QTextCursor.MoveOperation.End)
    window.close()
