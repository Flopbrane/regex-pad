"""教材更新、ブラウザー起動、ポータブル配置の回帰検証。"""

from __future__ import annotations

import json
import os
import sys
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QMenu

import reference_help
from main import MainWindow

ROOT = Path(__file__).resolve().parents[1] / "resources" / "help"


@pytest.fixture(scope="session")
def app() -> QApplication:
    application = QApplication.instance() or QApplication(sys.argv)
    assert isinstance(application, QApplication)
    return application


def test_shipped_catalog_and_local_links() -> None:
    """全ページと依存ファイルが配布対象resources内で完結する。"""
    groups = reference_help.load_help_catalog(ROOT)
    assert len(groups) == 4
    assert sum(len(group["pages"]) for group in groups) == 25

    class Links(HTMLParser):
        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            attributes = dict(attrs)
            for key in ("href", "src"):
                target = attributes.get(key)
                if target and not target.startswith(("https://", "#")):
                    assert (load_file_path.parent / target).is_file(), target
            if tag in {"script", "link", "img", "iframe"}:
                assert not any(
                    (attributes.get(key) or "").startswith(("http:", "https:", "//"))
                    for key in ("src", "href")
                )

    for load_file_path in ROOT.rglob("*.html"):
        load_data = load_file_path.read_text(encoding="utf-8")
        Links().feed(load_data)
        assert '<html lang="ja">' in load_data
        assert "�" not in load_data


@pytest.mark.parametrize("target", ["../outside.html", "https://example.com", "missing.html", "menu.json"])
def test_reject_invalid_targets(tmp_path: Path, target: str) -> None:
    with pytest.raises(ValueError):
        reference_help.resolve_help_page(tmp_path, target)


@pytest.mark.parametrize("load_data", [[], {}, {"version": 1, "groups": [None]}, {"version": 1, "groups": [{"title": "x", "pages": [None]}]}])
def test_reject_bad_catalog(tmp_path: Path, load_data: object) -> None:
    (tmp_path / "menu.json").write_text(json.dumps(load_data), encoding="utf-8")
    with pytest.raises((ValueError, TypeError)):
        reference_help.load_help_catalog(tmp_path)


def test_external_directory_preferred(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reference_help, "app_base_dir", lambda: tmp_path)
    monkeypatch.setattr(reference_help, "bundled_base_dir", lambda: tmp_path / "_internal")
    assert reference_help.help_directory() == tmp_path / "_internal" / "resources" / "help"
    (tmp_path / "help").mkdir()
    assert reference_help.help_directory() == tmp_path / "help"


def test_menu_opens_exact_topic_and_reloads(app: QApplication, tmp_path: Path) -> None:
    _ = app
    (tmp_path / "index.html").write_text("index", encoding="utf-8")
    for name in ("first", "second"):
        (tmp_path / f"{name}.html").write_text(name, encoding="utf-8")
    catalog = {"version": 1, "groups": [{"title": "分類", "pages": [
        {"title": name, "path": f"{name}.html"} for name in ("first", "second")
    ]}]}
    (tmp_path / "menu.json").write_text(json.dumps(catalog), encoding="utf-8")
    menu = QMenu()
    with patch.object(reference_help, "help_directory", return_value=tmp_path):
        reference_help.populate_help_menu(menu)
        submenu = menu.actions()[2].menu()
        assert isinstance(submenu, QMenu)
        with patch.object(reference_help.QDesktopServices, "openUrl", return_value=True) as opener:
            submenu.actions()[1].trigger()
            assert Path(opener.call_args.args[0].toLocalFile()) == tmp_path / "second.html"
        catalog["groups"][0]["title"] = "更新後"
        (tmp_path / "menu.json").write_text(json.dumps(catalog), encoding="utf-8")
        reference_help.populate_help_menu(menu)
        assert menu.actions()[2].text() == "更新後"


def test_broken_catalog_and_failed_open_are_reported(app: QApplication, tmp_path: Path) -> None:
    _ = app
    menu = QMenu()
    with patch.object(reference_help, "help_directory", return_value=tmp_path):
        reference_help.populate_help_menu(menu)
    with patch.object(reference_help.QMessageBox, "warning") as warning:
        menu.actions()[0].trigger()
        assert warning.called
    with (
        patch.object(reference_help.QDesktopServices, "openUrl", return_value=False),
        patch.object(reference_help.QMessageBox, "warning") as warning,
    ):
        reference_help.open_help_page(menu, ROOT, "index.html")
        assert warning.called


def test_main_window_help_preserves_document(app: QApplication) -> None:
    _ = app
    window = MainWindow()
    window.editor.setPlainText("本文 <br> と &lt;br&gt;")
    window.editor.document().setModified(False)
    cursor = window.editor.textCursor()
    cursor.setPosition(2)
    window.editor.setTextCursor(cursor)
    window.reference_help_menu.aboutToShow.emit()
    with patch.object(reference_help.QDesktopServices, "openUrl", return_value=True):
        window.reference_help_menu.actions()[0].trigger()
    assert window.editor.toPlainText() == "本文 <br> と &lt;br&gt;"
    assert not window.editor.document().isModified()
    assert window.editor.textCursor().position() == 2
    assert window.user_help_action in window.help_menu.actions()
    assert window.schema_reference_action in window.help_menu.actions()
    window.close()
