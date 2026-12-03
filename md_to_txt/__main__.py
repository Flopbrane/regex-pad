"""python -m md_to_txt によるファイル変換。"""

import argparse
import os
import tempfile
from pathlib import Path

from .converter import markdown_to_text, transcript_to_markdown


def main() -> None:
    parser = argparse.ArgumentParser(description="時刻付き文字起こし / Markdown を整形")
    parser.add_argument("load_file_path", type=Path)
    parser.add_argument("save_file_path", type=Path)
    parser.add_argument("--format", choices=("transcript-md", "md-txt"), required=True)
    parser.add_argument("--title", default="", help="transcript-md の文書タイトル")
    parser.add_argument("--force", action="store_true", help="既存の出力ファイルを置換")
    args = parser.parse_args()

    load_file_path = args.load_file_path.resolve()
    save_file_path = args.save_file_path.resolve()
    if load_file_path == save_file_path:
        parser.error("入力と出力に同じファイルを指定できません")
    if save_file_path.exists() and not args.force:
        parser.error("出力先が既に存在します（置換するには --force）")
    load_data = load_file_path.read_text(encoding="utf-8-sig")
    save_data = (
        transcript_to_markdown(load_data, title=args.title)
        if args.format == "transcript-md"
        else markdown_to_text(load_data)
    )
    save_file_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=save_file_path.parent,
            prefix=f".{save_file_path.name}.", suffix=".tmp", delete=False,
        ) as save_file:
            temporary_path = Path(save_file.name)
            save_file.write(save_data)
        if not args.force and save_file_path.exists():
            parser.error("保存中に出力先が作成されました。上書きしません")
        os.replace(temporary_path, save_file_path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
