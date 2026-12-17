"""記事ごとに有効化できる編集方針の確認項目を扱う。"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from search.css_lint import parse_inline_style_values
from search.html_typo_lint import HtmlTypoLintMessage

POLICY_DIRECTIVE = "<!-- regexpad:editing-policy -->"
ROLE_PALETTE = {
    "body": ("#244B35", "#EDF9ED"),
    "important": ("#705000", "#FFF3B0"),
    "info": ("#24445C", "#E8F4FC"),
    "advice": ("#165C59", "#DEF5F2"),
    "caution": ("#8A4B08", "#FFF0DB"),
    "warning": ("#A51D32", "#FDE8EC"),
}
_FOREGROUND_TO_BACKGROUND = dict(ROLE_PALETTE.values())
_BACKGROUND_TO_FOREGROUND = {background: foreground for foreground, background in ROLE_PALETTE.values()}
_PAIRED_MARKERS = frozenset({"@@@IMPORTANT", "@@@INFO", "@@@ADVICE", "@@@CAUTION", "@@@WARNING", "@@@BOX"})
_MARKER_LINE = re.compile(r' {0,3}(@@@[A-Za-z_][A-Za-z_0-9]*)(?:\(style="[^"]*"\))?[ \t]*$')
_H3_LINE = re.compile(r" {0,3}###(?:[ \t]|$)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")


def _note(key: str, line_number: int, **values: str) -> HtmlTypoLintMessage:
    """編集方針の指摘を保存を妨げない参考情報として作る。"""
    return HtmlTypoLintMessage("info", f"editorial_policy.{key}", line_number, values, "editorial_policy")


def _without_markdown_code(lines: list[str]) -> list[str]:
    """コードフェンスと行内コードを除き、診断の行番号を保持する。"""
    fence: str | None = None
    result: list[str] = []
    for line in lines:
        match = _FENCE.fullmatch(line)
        if fence is not None:
            if (
                match is not None and match[1].startswith(fence)
                and not match[2].strip()
            ):
                fence = None
            result.append("")
        elif match is not None:
            fence = match[1]
            result.append("")
        else:
            result.append(_INLINE_CODE.sub(lambda item: " " * len(item[0]), line))
    return result


def _palette_note(style: str, line_number: int) -> HtmlTypoLintMessage | None:
    """既定色を含む前景と背景の組み合わせだけを確認する。"""
    values = parse_inline_style_values(style, reject_duplicates=True)
    if not values or not values.get("color") or not values.get("background-color"):
        return None
    foreground, background = (
        re.sub(r"\s*!\s*important\s*$", "", values[key], flags=re.IGNORECASE).strip().upper()
        for key in ("color", "background-color")
    )
    expected_background = _FOREGROUND_TO_BACKGROUND.get(foreground)
    if expected_background is not None and expected_background != background:
        return _note("color_pair", line_number, property="background-color", actual=background, expected=expected_background)
    if expected_background is None and background in _BACKGROUND_TO_FOREGROUND:
        return _note("color_pair", line_number, property="color", actual=foreground, expected=_BACKGROUND_TO_FOREGROUND[background])
    return None


class _PolicyHtmlScanner(HTMLParser):
    """有効化コメントとHTML上の見出し・配色を確認する。"""

    CDATA_CONTENT_ELEMENTS = (  # pyright: ignore[reportGeneralTypeIssues]
        "script", "style", "textarea", "title", "xmp", "iframe", "noembed", "noframes", "pre", "code",
    )

    def __init__(self, lines: list[str]) -> None:
        """コメントと診断を収集する状態を作る。"""
        super().__init__()
        self.lines = lines
        self.enabled = False
        self.example_lines: set[int] = set()
        self.issues: list[HtmlTypoLintMessage] = []
        self._example_starts: list[tuple[str, int]] = []

    def handle_comment(self, data: str) -> None:
        """独立行の有効化コメントを認識し、コメント内の例を除外する。"""
        line_number, _ = self.getpos()
        if data.strip() == "regexpad:editing-policy" and self.lines[line_number - 1].strip() == POLICY_DIRECTIVE:
            self.enabled = True
        self.example_lines.update(range(line_number, line_number + data.count("\n") + 1))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """開始タグの見出しレベルと既定色の組み合わせを確認する。"""
        line_number, _ = self.getpos()
        if tag in self.CDATA_CONTENT_ELEMENTS:
            self._example_starts.append((tag, line_number))
        if tag == "h3":
            self.issues.append(_note("heading3", line_number, current="<h3>", suggested="<h2>"))
        if tag in {"strong", "span", "u", "div"}:
            styles = [value for name, value in attrs if name == "style" and value]
            if len(styles) == 1:
                issue = _palette_note(styles[0], line_number)
                if issue is not None:
                    self.issues.append(issue)

    def handle_endtag(self, tag: str) -> None:
        """HTMLのコード例や生テキスト内の行をMarkdown診断から除く。"""
        if tag in self.CDATA_CONTENT_ELEMENTS:
            for index in range(len(self._example_starts) - 1, -1, -1):
                opened_tag, start = self._example_starts[index]
                if opened_tag == tag:
                    line_number, _ = self.getpos()
                    self.example_lines.update(range(start, line_number + 1))
                    del self._example_starts[index:]
                    break

    def finish(self) -> None:
        """解析を閉じ、終了タグのないコード例の残りを除く。"""
        self.close()
        if self._example_starts:
            self.example_lines.update(range(self._example_starts[0][1], len(self.lines) + 1))


def markdown_marker_lint_lines(lines: list[str]) -> list[str]:
    """コードフェンス・字下げコード・HTML例文・レイアウトを行番号を保って隠す。"""
    scanner = _PolicyHtmlScanner(lines)
    result: list[str] = []
    fence: str | None = None
    in_layout = False
    try:
        for line in lines:
            inside = bool(scanner._example_starts) or scanner.rawdata.lstrip().startswith("<!--")
            match = _FENCE.fullmatch(line)
            if fence is not None:
                if match is not None and match[1].startswith(fence) and not match[2].strip():
                    fence = None
                result.append("")
                scanner.feed("\n")
                continue
            if not inside and re.match(r" {0,3}:::", line):
                in_layout = not in_layout
                result.append("")
                scanner.feed("\n")
                continue
            if in_layout or (not inside and not re.match(r" {0,3}\S", line)):
                result.append("")
                scanner.feed("\n")
                continue
            if not inside and match is not None:
                fence = match[1]
                result.append("")
                scanner.feed("\n")
                continue
            visible = line if inside else _INLINE_CODE.sub(lambda item: " " * len(item[0]), line)
            result.append(visible)
            scanner.feed(visible + "\n")
        scanner.finish()
    except AssertionError:
        pass  # 壊れたHTMLでも、それまでに確定した範囲は除外する。
    for number in scanner.example_lines:
        if 1 <= number <= len(result):
            result[number - 1] = ""
    return result


def lint_editorial_policy(source: str, *, markdown: bool) -> list[HtmlTypoLintMessage]:
    """編集方針を指定した文書の見出し、役割マーカー、配色を確認する。"""
    if POLICY_DIRECTIVE not in source:
        return []
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if markdown:
        lines = _without_markdown_code(lines)
    scanner = _PolicyHtmlScanner(lines)
    try:
        scanner.feed("\n".join(lines))
        scanner.finish()
    except AssertionError:
        return []  # HTMLParser cannot recover from some malformed declarations.
    if not scanner.enabled:
        return []
    if not markdown:
        return scanner.issues

    opened: tuple[str, int] | None = None
    for line_number, line in enumerate(lines, start=1):
        if line_number in scanner.example_lines:
            continue
        if _H3_LINE.match(line):
            scanner.issues.append(_note("heading3", line_number, current="###", suggested="##"))
        match = _MARKER_LINE.fullmatch(line)
        if match is None:
            continue
        marker = match[1]
        if marker in _PAIRED_MARKERS:
            if opened is not None:
                scanner.issues.append(_note("unclosed_marker", opened[1], marker=opened[0]))
            opened = (marker, line_number)
        elif marker == "@@@END":
            if opened is None:
                scanner.issues.append(_note("unexpected_end", line_number))
            opened = None
        elif marker != "@@@TABLE":
            scanner.issues.append(_note("unknown_marker", line_number, marker=marker))
    if opened is not None:
        scanner.issues.append(_note("unclosed_marker", opened[1], marker=opened[0]))
    return scanner.issues
