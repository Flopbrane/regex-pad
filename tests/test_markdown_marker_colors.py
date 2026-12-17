"""Markdown の囲み・表で色見本の対象を調べる。"""

from editor.inline_color import markdown_marker_colors


def test_marker_styles_only_and_offsets() -> None:
    line = '😀@@@INFO(style="color:#24445C;background-color:#E8F4FC")'
    assert markdown_marker_colors(line)[0] == []  # マーカーは行頭に置く
    line = '@@@INFO(style="color:#24445C;background-color:#E8F4FC")'
    assert markdown_marker_colors(line)[0] == [
        (line.index("#24445C"), "#24445C"),
        (line.index("#E8F4FC"), "#E8F4FC"),
    ]
    table = '@@@TABLE(style="border-color:#aabbcc;header-background-color:#112233")'
    assert [code for _, code in markdown_marker_colors(table)[0]] == ["#aabbcc", "#112233"]
    assert markdown_marker_colors('本文 #112233 と `@@@INFO(style="color:#abcdef")`')[0] == []


def test_fences_hide_markers_until_matching_closer() -> None:
    marker = '@@@INFO(style="color:#112233")'
    _, state = markdown_marker_colors("````mermaid")
    assert state == 4
    assert markdown_marker_colors(marker, state) == ([], state)
    assert markdown_marker_colors("```", state) == ([], state)
    assert markdown_marker_colors("````", state) == ([], 0)
    assert markdown_marker_colors(marker)[0] == [(marker.index("#112233"), "#112233")]
