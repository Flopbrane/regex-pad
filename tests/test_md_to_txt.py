from md_to_txt import markdown_to_text, transcript_to_markdown


def test_transcript_preserves_speech_and_marks_each_timestamp() -> None:
    source = "00分00秒 はい321はい。\n\n00分21秒 産後は環境の変化もあります。\n"
    assert transcript_to_markdown(source, title="問1") == (
        "# 問1\n\n## 00:00\nはい321はい。\n\n"
        "## 00:21\n産後は環境の変化もあります。\n"
    )


def test_markdown_heading_spacer_and_unrelated_marker() -> None:
    source = "# 問1\n\n## 00:21\n本文。\n@@@\n## 00:35\nちょっと待って。\n@@@INFO\n"
    result = markdown_to_text(source)
    assert "【00:21】\n\n本文。" in result
    assert "本文。\n\n\n【00:35】" in result
    assert "@@@INFO" in result
    assert "# 問1" not in result


def test_unrecognized_lines_are_not_rewritten() -> None:
    assert transcript_to_markdown("メモ 00分21秒 発言\n") == "メモ 00分21秒 発言\n"
    assert markdown_to_text("**強調**、[リンク](https://example.com)\n") == (
        "**強調**、[リンク](https://example.com)\n"
    )


def test_code_fence_does_not_transform_heading_or_spacer() -> None:
    source = "```md\n## 00:42\n@@@\n```\n## 00:35\n"
    result = markdown_to_text(source)
    assert "```md\n## 00:42\n@@@\n```" in result
    assert "【00:35】" in result
