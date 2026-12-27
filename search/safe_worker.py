"""Private worker entry point; accept only fixed local editor operations."""

from __future__ import annotations

import json
import re
import sys

from search import isolated_execution as execution

SEARCH_METHODS = frozenset({"analyze_matches", "validate_replacement", "find_all", "find_exclusion_matches",
                            "find_next", "find_previous", "replace_all", "replace_match",
                            "expand_replacements", "preview_replacement"})
DICTIONARY_METHODS = frozenset({"find_current_paragraph_block", "lint_paragraph_insertion", "build_paragraph_block",
                                "build_spacer_block", "build_html_code_block", "build_decorated_block",
                                "split_paragraph_insert_spacer", "split_paragraph_insert_html",
                                "wrap_selection_as_code_block", "wrap_selection_as_decorated_block"})


def _handle(packet: bytes) -> bytes:
    from editor import paragraph_insert_rules, paragraph_splitter
    from editor.paragraph_insert_rules import ParagraphInsertDictionaryError
    from editor.paragraph_splitter import ParagraphSplitError
    from macro.macro_model import MacroCompiler
    from macro.macro_runner import MacroRunner
    from search.search_engine import SearchEngine

    try:
        request = json.loads(packet)
        args, kwargs = execution.decode(request["args"]), execution.decode(request["kwargs"])
        kind, method = request["kind"], request["method"]
        if kind == "search" and method in SEARCH_METHODS:
            for key, value in zip(("source", "pattern", "replacement"), args):
                if isinstance(value, str):
                    limit = execution.MAX_PACKET_BYTES if key == "source" else execution.MAX_REPLACEMENT_CHARS
                    if len(value) > limit:
                        raise execution.ExecutionStopped("Operation text limit reached")
            target = SearchEngine()
        elif kind == "macro" and method == "run":
            if len(args[0].steps) > 1000:
                raise execution.ExecutionStopped("Macro exceeds 1000 steps")
            target = MacroRunner()
        elif kind == "macro_prepare" and method == "prepare":
            target = MacroCompiler
        elif kind == "dictionary" and method in DICTIONARY_METHODS:
            target = paragraph_splitter
        elif kind == "dictionary" and method == "load_paragraph_insert_rule_book":
            target = paragraph_insert_rules
        else:
            raise execution.ExecutionStopped("Unsupported worker operation")
        value = getattr(target, method)(*args, **kwargs)
        response = {"ok": True, "value": execution.encode(value)}
    except execution.ExecutionStopped as error:
        response = {"ok": False, "error": {"type": "stopped", "message": str(error)}}
    except ParagraphSplitError as error:
        response = {"ok": False, "error": {"type": "paragraph", "message": error.message_key, "values": error.values}}
    except ParagraphInsertDictionaryError as error:
        response = {"ok": False, "error": {"type": "dictionary", "message": str(error)}}
    except re.error as error:
        response = {"ok": False, "error": {"type": "regex", "message": error.msg,
                                          "pattern": error.pattern, "pos": error.pos}}
    except IndexError as error:
        response = {"ok": False, "error": {"type": "index", "message": str(error)}}
    except ValueError as error:
        response = {"ok": False, "error": {"type": "value", "message": str(error)}}
    except Exception as error:  # noqa: BLE001 - A worker crash must never alter editor text.
        response = {"ok": False, "error": {"type": "stopped", "message": type(error).__name__}}
    result = json.dumps(response, ensure_ascii=True).encode("utf-8") + b"\n"
    if len(result) > execution.MAX_PACKET_BYTES:
        return b'{"ok":false,"error":{"type":"stopped","message":"Operation output exceeds 8 MiB"}}\n'
    return result


def main() -> int:
    execution.IN_WORKER = True
    while True:
        packet = sys.stdin.buffer.readline(execution.MAX_PACKET_BYTES + 1)
        if not packet:
            return 0
        if len(packet) > execution.MAX_PACKET_BYTES or not packet.endswith(b"\n"):
            return 2
        sys.stdout.buffer.write(_handle(packet))
        sys.stdout.buffer.flush()
        packet = b""


if __name__ == "__main__":
    raise SystemExit(main())
