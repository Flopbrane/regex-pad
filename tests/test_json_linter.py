"""JSON and wp-conv dictionary diagnostics on the editor's current buffer."""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from json_linter import lint_json_document
from main import MainWindow


def test_strict_syntax_and_exact_duplicate_key_line() -> None:
    source = '{"item": 1,\n "item":\n 2,\n "child": {"item": 3}}'
    [duplicate] = lint_json_document(source)
    assert duplicate.message_key == "json_linter.duplicate"
    assert duplicate.line_number == 2
    [syntax] = lint_json_document('{"item": NaN}')
    assert syntax.message_key == "json_linter.syntax"
    assert not lint_json_document(' \n[{"item":1},{"item":2}]')


def test_rule_diagnostics_reference_cycle_regex_and_companion(tmp_path: Path) -> None:
    standard = tmp_path / "standard_dict"
    standard.mkdir()
    replacements = tmp_path / "replace_dict"
    replacements.mkdir()
    (replacements / "replace_blocks.json").write_text('{"demo": {"existing": "{value}"}}', encoding="utf-8")
    source = json.dumps({
        "demo": {
            "a": {"$ref": "demo.b"},
            "b": {"$ref": "demo.a"},
            "unknown": {"$ref": "demo.missing"},
            "bad_regex": {"$type": "regex", "pattern": "["},
            "bad_template": {"$type": "template", "name": "demo.missing"},
        }
    })
    issues = lint_json_document(source, standard / "standard_rules.json")
    assert {"json_linter.cycle", "json_linter.reference", "json_linter.regexp",
            "json_linter.template_reference"} <= {issue.message_key for issue in issues}


def test_table_dictionary_reports_bad_templates_and_duplicate_css() -> None:
    source = json.dumps({
        "schema_version": 1,
        "standard_table": {
            "row": "<tr></tr>",
            "cell": "<td>{bad.attribute}</td>",
            "cell_style": {"th": "padding:1px;padding:2px", "td": "color:red;"},
        },
        "custom_html": {"block_open": "<!-- wp:html -->", "block_close": "<!-- /wp:html -->"},
    })
    issues = lint_json_document(source, Path("replace_tables.json"))
    assert {"json_linter.template_required", "json_linter.template",
            "json_linter.cell_duplicate"} <= {issue.message_key for issue in issues}
    assert not lint_json_document(source, Path("unrelated.json"))


def test_json_f7_checks_unsaved_buffer_without_changing_it(tmp_path: Path, monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    window = MainWindow(settings_path=tmp_path / "config.json", restore_unsaved_backup=False)
    source = '{"one":1,\n "one":2}'
    editor = window.create_editor_tab(text=source, save_file_path=tmp_path / "other.json", modified=True)
    reports = []
    monkeypatch.setattr(window, "_show_grammar_check_dialog_for_editor", lambda *args: reports.append(args))
    window.grammar_check_action.trigger()
    assert editor.grammar_issue_lines == [2]
    assert editor.toPlainText() == source
    assert editor.document().isModified()
    assert reports and reports[0][2][0][0] == 2
