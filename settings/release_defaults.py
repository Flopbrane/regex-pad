"""開発用の設定を読み込まず、配布用の初期設定を生成・検証する。"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from settings.settings_manager import EditorSettings


def default_release_data() -> dict[str, Any]:
    """GUIと共通の標準設定をJSON互換の値にする。"""
    return json.loads(json.dumps(asdict(EditorSettings())))


def verify_release_settings(load_file_path: Path) -> None:
    """余分なキーや個人設定を含む設定を受け付けない。"""
    load_data = json.loads(load_file_path.read_text(encoding="utf-8-sig"))
    expected = default_release_data()
    # Compare canonical JSON as well, to distinguish false/0 and true/1.
    if json.dumps(load_data, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Release settings differ from EditorSettings defaults.")


def write_release_settings(save_file_path: Path) -> None:
    """一時ファイルを検証した後に、配布先の設定を安全に置き換える。"""
    save_file_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=save_file_path.parent, delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            json.dump(default_release_data(), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        verify_release_settings(temporary_path)
        temporary_path.replace(save_file_path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def main() -> None:
    """ビルドスクリプトから生成または検証を明示的に実行する。"""
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", type=Path, dest="save_file_path")
    action.add_argument("--verify", type=Path, dest="load_file_path")
    arguments = parser.parse_args()
    if arguments.save_file_path is not None:
        write_release_settings(arguments.save_file_path)
    else:
        verify_release_settings(arguments.load_file_path)


if __name__ == "__main__":
    main()
