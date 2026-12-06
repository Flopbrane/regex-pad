"""Verify field preservation, invalid input, and SSV ambiguity handling."""

from __future__ import annotations

import pytest

from editor.delimited_table import (
    DelimitedTableError,
    delimited_to_markdown,
    suggest_delimiter,
)


@pytest.mark.parametrize(("mode", "separator"), [("csv", ","), ("tsv", "\t"), ("semicolon", ";")])
def test_delimiters_preserve_empty_cells(mode: str, separator: str) -> None:
    source = f"ID{separator}title{separator}date\r\n101{separator}{separator}2026-11-01 07:00:00\r\n"
    result = delimited_to_markdown(source, mode)
    assert result == (
        "| ID | title | date |\n| --- | --- | --- |\n"
        "| 101 |  | 2026-11-01 07:00:00 |"
    )


def test_csv_quotes_multiline_bom_and_literal_markdown() -> None:
    source = '\ufeffID,title\r\n\r\n101,"a,b ""quoted""\r\n<script>|*x*_y_`z`[link]\\end"\r\n'
    result = delimited_to_markdown(source)
    assert 'a,b "quoted"<br>&lt;script&gt;&#124;&#42;x&#42;&#95;y&#95;' in result
    assert '&#96;z&#96;&#91;link&#93;&#92;end' in result
    assert len(result.splitlines()) == 3


def test_tsv_retains_leading_and_trailing_empty_fields() -> None:
    result = delimited_to_markdown('a\tb\tc\n\tvalue\t', 'tsv')
    assert result.endswith('|  | value |  |')


def test_no_header_does_not_lose_first_data_row() -> None:
    result = delimited_to_markdown('101,朝\n102,夜', first_row_header=False, column_label='列{number}')
    assert result == '| 列1 | 列2 |\n| --- | --- |\n| 101 | 朝 |\n| 102 | 夜 |'


def test_space_runs_preserve_date_and_quoted_double_spaces() -> None:
    source = 'ID  post_title  post_date\n101  "朝  のケア"  2026-11-01 07:00:00'
    result = delimited_to_markdown(source, 'spaces')
    assert result.endswith('| 101 | 朝  のケア | 2026-11-01 07:00:00 |')


def test_single_spaces_require_explicit_merge_for_unquoted_date() -> None:
    source = 'ID post_title post_date\n\n101 朝のケア 2026-11-01 07:00:00\n102 メモ術 2026-11-02 13:30:00'
    with pytest.raises(DelimitedTableError) as raised:
        delimited_to_markdown(source, 'ssv')
    assert raised.value.key == 'delimited_table.width'
    assert raised.value.values == {'line': 3, 'expected': 3, 'actual': 4}
    result = delimited_to_markdown(source, 'ssv', merge_last=True)
    assert '| 101 | 朝のケア | 2026-11-01 07:00:00 |' in result
    assert '| 102 | メモ術 | 2026-11-02 13:30:00 |' in result


def test_quoted_space_fields_do_not_need_merging() -> None:
    result = delimited_to_markdown('ID title date\n101 "朝 のケア" "2026-11-01 07:00:00"', 'ssv')
    assert result.endswith('| 101 | 朝 のケア | 2026-11-01 07:00:00 |')


@pytest.mark.parametrize('mode', ['ssv', 'spaces'])
def test_ssv_ignores_indent_blank_lines_and_trailing_spaces_but_keeps_quoted_empty(mode: str) -> None:
    result = delimited_to_markdown('  ID  title  \n   \n  101  ""   \n', mode)
    assert result == '| ID | title |\n| --- | --- |\n| 101 |  |'


def test_space_runs_handle_escaped_quotes_and_quoted_newlines() -> None:
    result = delimited_to_markdown('a  b\n1  "x "" y\nz"', 'spaces')
    assert result.endswith('| 1 | x " y<br>z |')


@pytest.mark.parametrize('mode', ['ssv', 'spaces'])
def test_ssv_quotes_inside_unquoted_fields_remain_literal(mode: str) -> None:
    assert delimited_to_markdown('a  b\nx"y  z', mode).endswith('| x"y | z |')


@pytest.mark.parametrize('source', ['a,b\n1', 'a,b\n1,2,3', 'a,b\n"unterminated,2'])
def test_invalid_data_is_rejected_without_padding_or_truncation(source: str) -> None:
    with pytest.raises(DelimitedTableError):
        delimited_to_markdown(source, merge_last=True)


@pytest.mark.parametrize('source', ['', '\n\n', '   '])
def test_empty_data_is_rejected(source: str) -> None:
    with pytest.raises(DelimitedTableError, match='delimited_table.empty'):
        delimited_to_markdown(source)


def test_single_column_is_rejected() -> None:
    with pytest.raises(DelimitedTableError, match='delimited_table.no_columns'):
        delimited_to_markdown('ID title\n101 sample', 'csv')


@pytest.mark.parametrize(('source', 'mode'), [
    ('a,b\n1,2', 'csv'), ('a\tb\n1\t2', 'tsv'), ('a;b\n1;2', 'semicolon'),
    ('a  b\n1  2', 'spaces'), ('a b\n1 2', 'ssv'),
])
def test_format_suggestion(source: str, mode: str) -> None:
    assert suggest_delimiter(source) == mode
