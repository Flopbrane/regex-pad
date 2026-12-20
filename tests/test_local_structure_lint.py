"""入力中に全文検査をせず、WordPressのブロック対応を局所的に検査できることを確認する。"""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox

import main as main_module
from editor.edit_mode import EditMode
from main import MainWindow


def _replace_range(window: MainWindow, start: int, end: int, replacement: str) -> None:
    """指定されたQtの範囲をテスト用の文字列で置き換える。"""
    cursor = QTextCursor(window.editor.document())
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    cursor.insertText(replacement)


def test_moving_heading_tail_into_paragraph_removes_stale_red_band(tmp_path: Path, monkeypatch) -> None:
    """移動の見出しの後半への段落が古くなったの赤帯を取り除くことを確認する。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    heading = (
        '<!-- wp:heading -->\n<h2 class="wp-block-heading">'
        "小見出しの前半 後半の文</h2>\n<!-- /wp:heading -->"
    )
    next_heading = '\n<!-- wp:heading -->\n<h2 class="wp-block-heading">次の見出し</h2>\n<!-- /wp:heading -->'
    window.editor.setPlainText(heading + next_heading)
    new_ending = (
        '</h2>\n<!-- /wp:heading -->\n\n<!-- wp:paragraph -->\n'
        '<p><span style="font-size: 26px;">後半の文</span></p>\n<!-- /wp:paragraph -->'
    )
    original_lint = window._lint_document
    monkeypatch.setattr(
        window, "_lint_document",
        lambda _source: (_ for _ in ()).throw(AssertionError("full lint on typing")),
    )
    start = heading.index(" 後半")
    _replace_range(window, start, len(heading), new_ending)
    edited = window.editor.toPlainText()
    assert edited == heading[:start] + new_ending + next_heading
    assert window.editor.grammar_issue_lines == []
    assert original_lint(edited) == []
    window.editor.undo()
    assert window.editor.toPlainText() == heading + next_heading
    assert window.editor.grammar_issue_lines == []


def test_pasted_unclosed_block_is_marked_only_after_manual_check(tmp_path: Path) -> None:
    """貼り付けられたの閉じられていないのブロックがマーカー付きのすぐにになることを確認する。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    window.editor.setPlainText("<!-- wp:paragraph -->\n<p>text</p>")
    assert window.editor.grammar_issue_lines == []
    window.run_grammar_check()
    assert window.editor.grammar_issue_lines == [1]


def test_backup_timer_stops_when_window_closes(tmp_path: Path) -> None:
    """ウインドウが閉じるの場合、バックアップのタイマーが停止することを確認する。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    assert window.auto_save_timer.isActive()
    assert window.close()
    assert not window.auto_save_timer.isActive()


def test_self_closing_wordpress_block_keeps_its_shape(tmp_path: Path) -> None:
    """自己終了のWordPressのブロックがその形を保持することを確認する。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    source = '<!-- wp:spacer {"height":"20px"} /-->'
    window.editor.setPlainText(source)
    _replace_range(window, source.index("20px"), source.index("20px") + 2, "30")
    assert window.editor.grammar_issue_lines == []


def test_empty_color_value_waits_for_explicit_full_check(tmp_path: Path) -> None:
    """空の色指定は、明示的に全文を検査したときに診断されることを確認する。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    source = (
        '<!-- wp:paragraph -->\n'
        '<p><mark style="color:#333333;">本文</mark></p>\n'
        '<!-- /wp:paragraph -->'
    )
    window.editor.setPlainText(source)
    start = source.index("#333333")
    _replace_range(window, start, start + len("#333333"), " ")
    assert window.editor.grammar_issue_lines == []
    assert any(
        issue.message_key == "css_lint.empty_value"
        for issue in window._lint_document(window.editor.toPlainText())
    )


@pytest.mark.parametrize("low_load", [False, True])
def test_spacer_lint_runs_only_at_manual_or_pre_save_check(tmp_path: Path, monkeypatch, low_load: bool) -> None:
    """負荷モードを問わず編集中の診断を省き、手動と保存前に不一致を検出する。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({"reduced_error_check_enabled": low_load}), encoding="utf-8")
    window = MainWindow(
        settings_path=settings_path,
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    source = (
        '<!-- wp:spacer {"height":"25px"} -->\n'
        '<div style="height:25px" aria-hidden="true" class="wp-block-spacer"></div>\n'
        '<!-- /wp:spacer -->'
    )
    with monkeypatch.context() as patch:
        def fail_automatic_check(*_args, **_kwargs):
            """本文の編集中に診断が走った場合は失敗させる。"""
            raise AssertionError("automatic WordPress check while editing")

        patch.setattr(main_module, "lint_html_with_recovery", fail_automatic_check)
        window.editor.setPlainText(source)
        start = source.index("25px")
        _replace_range(window, start, start + 2, "30")
        window._set_edit_mode(EditMode.HTML)
        assert window.editor.grammar_issue_lines == []

    window.html_typo_lint_enabled = True
    def reject_save(*_args):
        """保存前の確認が表示されている間に該当行の赤帯を確認する。"""
        assert window.editor.grammar_issue_lines == [1]
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", reject_save)
    assert not window._confirm_save_after_grammar_check(window.editor.toPlainText())
    assert window.editor.grammar_issue_lines == []
    window.run_grammar_check()
    assert window.editor.grammar_issue_lines == [1]
    _replace_range(window, start, start + 2, "25")
    assert window.editor.grammar_issue_lines == []
