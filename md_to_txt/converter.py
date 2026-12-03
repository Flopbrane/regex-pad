"""時刻見出し付き Markdown と読みやすいプレーンテキストへの変換。"""

import re

_TIME_LINE = re.compile(
    r"^(?P<time>(?:\d+時間)?\d{1,2}分\d{2}秒|\d{1,2}:\d{2}(?::\d{2})?)"
    r"[ \t]+(?P<speech>.*)$"
)
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_SPACER = re.compile(r"^[ \t]*@@@[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(?P<marker>`{3,}|~{3,})")


def _format_time(label: str) -> str:
    if "分" not in label:
        return label
    hours, separator, remainder = label.partition("時間")
    prefix = f"{int(hours):02d}:" if separator else ""
    if not separator:
        remainder = hours
    minutes, seconds = remainder.removesuffix("秒").split("分")
    return f"{prefix}{int(minutes):02d}:{int(seconds):02d}"


def contains_timestamped_line(load_data: str) -> bool:
    """文字起こしに見出し化できる行頭の時刻があるか確認する。"""
    return any(_TIME_LINE.match(line) for line in load_data.splitlines())


def transcript_to_markdown(load_data: str, *, title: str = "") -> str:
    """行頭の時刻だけを見出しにする。発言の訂正や話者推定はしない。"""
    output: list[str] = []
    if title.strip():
        output.extend([f"# {title.strip()}", ""])
    for line in load_data.splitlines():
        match = _TIME_LINE.match(line)
        if match is None:
            output.append(line)
            continue
        if output and output[-1] != "":
            output.append("")
        output.append(f"## {_format_time(match['time'])}")
        output.append(match["speech"])
    return "\n".join(output).rstrip("\n") + "\n" if output else ""


def markdown_to_text(load_data: str) -> str:
    """見出しと単独行の @@@ を整形する。本文は原文のまま保つ。"""
    output: list[str] = []
    fence_char = ""
    fence_width = 0

    def blank_lines(count: int) -> None:
        while output and output[-1] == "":
            output.pop()
        if output:
            output.extend([""] * count)

    for line in load_data.splitlines():
        fence = _FENCE.match(line)
        if fence_char:
            output.append(line)
            if fence and fence["marker"][0] == fence_char and len(fence["marker"]) >= fence_width:
                fence_char = ""
            continue
        if fence:
            fence_char = fence["marker"][0]
            fence_width = len(fence["marker"])
            output.append(line)
            continue
        heading = _HEADING.match(line)
        if heading:
            level = len(heading[1])
            label = heading[2]
            if output and output[-1] != "":
                output.append("")
            if level == 1:
                output.extend([label, "━" * min(max(len(label), 8), 32)])
            elif level == 2:
                output.append(f"【{label}】")
            else:
                output.append(f"{'  ' * (level - 3)}■ {label}")
            output.append("")
        elif _SPACER.fullmatch(line):
            blank_lines(2)
        elif line.strip():
            output.append(line)
        elif output and output[-1] != "":
            output.append("")
    return "\n".join(output).rstrip("\n") + "\n" if output else ""
