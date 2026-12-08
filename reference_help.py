"""外部JSONから実践リファレンスのメニューを作る。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMenu, QMessageBox, QWidget

from portable_runtime import app_base_dir, bundled_base_dir


def help_directory() -> Path:
    """EXE横の教材を優先し、なければ同梱教材を使う。"""
    external = app_base_dir() / "help"
    return external if external.is_dir() else bundled_base_dir() / "resources" / "help"


def resolve_help_page(root: Path, relative_path: str) -> Path:
    """教材フォルダー内にあるHTMLファイルだけを許可する。"""
    load_file_path = (root / relative_path).resolve()
    if not load_file_path.is_relative_to(root.resolve()):
        raise ValueError("教材フォルダー外のパスは指定できません。")
    if load_file_path.suffix.lower() != ".html" or not load_file_path.is_file():
        raise ValueError(f"HTML教材が見つかりません: {relative_path}")
    return load_file_path


def load_help_catalog(root: Path) -> list[dict[str, Any]]:
    """全項目を検証してからメニュー定義を返す。"""
    load_data = json.loads((root / "menu.json").read_text(encoding="utf-8-sig"))
    if not isinstance(load_data, dict) or load_data.get("version") != 1:
        raise ValueError("menu.jsonのversionは1を指定してください。")
    groups = load_data.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ValueError("groupsに教材分類を指定してください。")
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("title"), str):
            raise TypeError("分類のtitleが不正です。")
        pages = group.get("pages")
        if not isinstance(pages, list) or not pages:
            raise ValueError("pagesに教材を指定してください。")
        for page in pages:
            if not isinstance(page, dict) or not isinstance(page.get("title"), str):
                raise TypeError("教材のtitleが不正です。")
            if not isinstance(page.get("path"), str):
                raise TypeError("教材のpathが不正です。")
            resolve_help_page(root, page["path"])
    return groups


def open_help_page(parent: QWidget, root: Path, relative_path: str) -> None:
    """開く直前にもパスを検証し、失敗を利用者へ知らせる。"""
    try:
        load_file_path = resolve_help_page(root, relative_path)
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(load_file_path))):
            raise OSError("既定ブラウザーで開けませんでした。")
    except (OSError, ValueError) as error:
        QMessageBox.warning(parent, "実践リファレンス", str(error))


def populate_help_menu(menu: QMenu) -> None:
    """メニューを開くたびにJSONを読み直す。本文をPythonへ埋め込まない。"""
    menu.clear()
    root = help_directory()
    try:
        groups = load_help_catalog(root)
        resolve_help_page(root, "index.html")
    except (OSError, ValueError, TypeError, RecursionError) as error:
        action = menu.addAction("教材を読み込めません（詳細）")
        message = str(error)
        action.triggered.connect(
            lambda _checked=False: QMessageBox.warning(menu, "実践リファレンス", message)
        )
        return
    index_action = menu.addAction("教材一覧（ブラウザーで開く）")
    index_action.triggered.connect(lambda: open_help_page(menu, root, "index.html"))
    menu.addSeparator()
    for group in groups:
        submenu = menu.addMenu(group["title"])
        for page in group["pages"]:
            action = submenu.addAction(page["title"])
            action.triggered.connect(
                lambda _checked=False, target=page["path"]: open_help_page(menu, root, target)
            )
