"""ホバーで表示する診断例と、エディターからの呼び出しを検証する。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QHelpEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QToolTip

import main as main_module
from editor.edit_mode import EditMode
from main import MainWindow
from search.diagnostic_hover import HOVER_CONTEXT_UNITS, diagnostic_hints_at

SPACER = (
    '<!-- wp:spacer {"height":"30px"} -->\n'
    '<div style="height:25px" aria-hidden="true" class="wp-block-spacer"></div>\n'
    '<!-- /wp:spacer -->'
)


@pytest.mark.parametrize(
    ("source", "token", "example"),
    [
        ('<!-- wp:spacer {"height": 30px} -->', "30px", '"30px"'),
        ('<!-- wp:spacer {height: "30px"} -->', "height", '"height":'),
        ('<!-- wp:heading {"level":"2"} -->', "level", '"level": 2'),
        ('<!-- wp:paragraph {"dropCap":"false"} -->', "dropCap", '"dropCap": false'),
    ],
)
def test_hover_suggests_correct_json_spelling(source: str, token: str, example: str) -> None:
    """数値と文字列、真偽値、引用符の有無に応じた記述例を返す。"""
    hints = diagnostic_hints_at(source, source.index(token))
    assert hints
    assert hints[0].values is not None
    assert hints[0].values["example"] == example


@pytest.mark.parametrize("token", ['"30px"', "25px"])
def test_spacer_hint_shows_both_values(token: str) -> None:
    """開始コメントとHTML側のどちらにマウスを置いても両方の値を得る。"""
    hints = diagnostic_hints_at(SPACER, SPACER.index(token))
    assert len(hints) == 1
    assert hints[0].message_key == "diagnostic_hover.mismatch"
    assert hints[0].values is not None
    assert hints[0].values["attribute_value"] == "30px"
    assert hints[0].values["html_value"] == "25px"


def test_style_hint_detects_extra_quote_and_valid_css_is_silent() -> None:
    """貼り付け時の余分な閉じ引用符を検出し、正常なタグでは表示しない。"""
    source = '<p style="color: #232323;background-color: #FFcdFc""></p>'
    hints = diagnostic_hints_at(source, source.index("color"))
    assert [hint.message_key for hint in hints] == ["diagnostic_hover.extra_style_quote"]
    fixed = source.replace('""', '"')
    assert not diagnostic_hints_at(fixed, fixed.index("color"))
    assert not diagnostic_hints_at(source, source.index("</p>"))
    comment = f"<!-- {source} -->"
    assert not diagnostic_hints_at(comment, comment.index("color"))


def test_qt_hover_is_local_read_only_and_gated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """実際のQtホバーイベントで局所診断を呼び、低負荷時などは省く。"""
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(
        settings_path=tmp_path / "settings.json",
        unsaved_backup_path=tmp_path / "backup.json",
        restore_unsaved_backup=False,
    )
    prefix = "intro\n" * 1400 + "😀 "
    source = prefix + SPACER + "\n" + "outro\n" * 1400
    window.editor.setPlainText(source)
    cursor = QTextCursor(window.editor.document())
    offset = source.index('"30px"') + 2   # 絵文字はQt上でUTF-16の2単位。
    cursor.setPosition(offset)
    window.editor.setTextCursor(cursor)
    window.show()
    app.processEvents()
    window.editor.centerCursor()
    point = window.editor.cursorRect(cursor).center()
    event = QHelpEvent(QEvent.Type.ToolTip, point, window.editor.viewport().mapToGlobal(point))

    sizes: list[int] = []
    shown: list[str] = []

    def record_analysis(text: str, position: int, **kwargs):
        """渡された抜粋の長さを記録し、実際の診断を実行する。"""
        sizes.append(len(text))
        return diagnostic_hints_at(text, position, **kwargs)

    def record_tooltip(_point: QPoint, text: str, *_args):
        """描画の代わりにQtへ渡された吹き出しの内容を記録する。"""
        shown.append(text)

    monkeypatch.setattr(main_module, "diagnostic_hints_at", record_analysis)
    monkeypatch.setattr(QToolTip, "showText", record_tooltip)
    QApplication.sendEvent(window.editor.viewport(), event)
    assert len(sizes) == 1 and sizes[0] <= 2 * HOVER_CONTEXT_UNITS
    assert len(shown) == 1 and "30px" in shown[0] and "25px" in shown[0]
    assert window.editor.toPlainText() == source
    assert window.editor.grammar_issue_lines == []
    assert window.editor.textCursor().position() == offset
    assert not window.editor.document().isModified()

    window.reduced_error_check_enabled = True
    QApplication.sendEvent(window.editor.viewport(), event)
    window.reduced_error_check_enabled = False
    window.hover_hints_enabled = False
    QApplication.sendEvent(window.editor.viewport(), event)
    window.hover_hints_enabled = True
    window._set_edit_mode(EditMode.TEXT)
    QApplication.sendEvent(window.editor.viewport(), event)
    assert len(sizes) == len(shown) == 1
    window.close()
