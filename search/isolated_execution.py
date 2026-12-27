"""Bounded JSON IPC to a killable worker; document text is never written here."""

from __future__ import annotations

import atexit
import inspect
import json
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from enum import Enum
from functools import lru_cache, wraps
from pathlib import Path
from typing import Any, Protocol

from search.process_limits import ProcessJob

MAX_PACKET_BYTES = 8 * 1024 * 1024
MAX_PATTERN_CHARS = 65536
MAX_REPLACEMENT_CHARS = 1024 * 1024
SEARCH_TIMEOUT = 2.0
MACRO_TIMEOUT = 10.0
IN_WORKER = False


class ExecutionStopped(re.error):
    """No operation result may be applied after a limit, cancellation or crash."""


class OperationGuard(Protocol):
    def cancelled(self) -> bool: ...
    def close(self) -> None: ...


GuardFactory = Callable[[], OperationGuard]
ACTIVE_GUARD: ContextVar[GuardFactory | None] = ContextVar("isolated_operation_guard", default=None)


@lru_cache(maxsize=1)
def _types() -> dict[str, type]:
    from editor.paragraph_insert_rules import (
        ParagraphGrammarRules,
        ParagraphInsertRule,
        ParagraphInsertRuleBook,
        TextReplacementRule,
    )
    from editor.paragraph_splitter import (
        ParagraphBlock,
        ParagraphInsertLintResult,
        ParagraphReplacement,
    )
    from macro.macro_model import MacroDefinition, MacroPreparation, MacroStep
    from macro.macro_preview import MacroPreview
    from macro.macro_runner import MacroRunResult, MacroStepResult
    from macro.validation_types import (
        MacroDiagnostic,
        MacroDiagnosticSeverity,
        MacroValidationResult,
    )
    from search.search_engine import (
        ReplaceResult,
        SearchAnalysis,
        SearchMatch,
        SearchOptions,
    )

    return {item.__name__: item for item in (
        ParagraphGrammarRules, ParagraphInsertRule, ParagraphInsertRuleBook, TextReplacementRule,
        ParagraphBlock, ParagraphInsertLintResult, ParagraphReplacement,
        MacroDefinition, MacroPreparation, MacroStep, MacroPreview, MacroRunResult, MacroStepResult,
        MacroDiagnostic, MacroDiagnosticSeverity, MacroValidationResult,
        ReplaceResult, SearchAnalysis, SearchMatch, SearchOptions,
    )}


def encode(value: Any) -> Any:
    from macro.json_bridge import MacroJsonBridge
    from macro.json_data_model import MacroJsonData

    if isinstance(value, Path):
        return {"type": "Path", "value": str(value)}
    if isinstance(value, MacroJsonData):
        if len(value.steps) > 1000:
            raise ExecutionStopped("Macro exceeds 1000 steps")
        return {"type": "MacroJsonData", "value": MacroJsonBridge.to_dict(value)}
    if isinstance(value, Enum):
        return {"type": type(value).__name__, "enum": value.value}
    if is_dataclass(value) and not isinstance(value, type):
        return {"type": type(value).__name__, "fields": {f.name: encode(getattr(value, f.name)) for f in fields(value)}}
    if isinstance(value, tuple):
        return {"tuple": [encode(item) for item in value]}
    if isinstance(value, list):
        return [encode(item) for item in value]
    if isinstance(value, dict):
        return {"dict": {key: encode(item) for key, item in value.items()}}
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise TypeError("Unsupported isolated operation value")


def decode(value: Any) -> Any:
    from macro.json_bridge import MacroJsonBridge

    if isinstance(value, list):
        return [decode(item) for item in value]
    if not isinstance(value, dict):
        return value
    if "tuple" in value:
        return tuple(decode(item) for item in value["tuple"])
    if "dict" in value:
        return {key: decode(item) for key, item in value["dict"].items()}
    name = value["type"]
    if name == "Path":
        return Path(value["value"])
    if name == "MacroJsonData":
        return MacroJsonBridge.from_dict(value["value"])
    cls = _types().get(name)
    if cls is None:
        raise ValueError("Unknown isolated operation value")
    if "enum" in value:
        return cls(value["enum"])
    return cls(**{key: decode(item) for key, item in value["fields"].items()})


class WorkerBroker:
    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.job: ProcessJob | None = None
        self.lock = threading.Lock()

    def close(self) -> None:
        process, self.process = self.process, None
        job, self.job = self.job, None
        if job is not None:
            job.close()
        if process is not None:
            if process.poll() is None:
                with suppress(OSError):
                    process.kill()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            if process.stdin is not None:
                with suppress(OSError, ValueError):
                    process.stdin.close()
            if process.stdout is not None:
                with suppress(OSError, ValueError):
                    process.stdout.close()

    def _start(self) -> subprocess.Popen[bytes]:
        if self.process is not None and self.process.poll() is None:
            return self.process
        self.close()
        command = ([sys.executable, "--isolated-worker"] if getattr(sys, "frozen", False)
                   else [sys.executable, "-m", "search.safe_worker"])
        process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=Path(__file__).resolve().parents[1], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.process = process
        try:
            self.job = ProcessJob(process.pid)
        except OSError:
            self.close()
            raise ExecutionStopped("Worker resource limits could not be enabled") from None
        return process

    def call(
        self, kind: str, method: str, args: tuple, kwargs: dict, *,
        timeout: float = SEARCH_TIMEOUT, guard_factory: GuardFactory | None = None,
    ) -> Any:
        if not self.lock.acquire(blocking=False):
            raise ExecutionStopped("Another search operation is still running")
        guard = None
        thread = None
        done = threading.Event()
        outcome: list[bytes | Exception] = []
        try:
            request = json.dumps({"kind": kind, "method": method, "args": encode(args), "kwargs": encode(kwargs)},
                                 ensure_ascii=True).encode("utf-8") + b"\n"
            if len(request) > MAX_PACKET_BYTES:
                raise ExecutionStopped("Operation input exceeds 8 MiB")
            selected_guard = guard_factory or ACTIVE_GUARD.get()
            guard = selected_guard() if selected_guard is not None else None
            deadline = time.monotonic() + timeout
            process = self._start()
            def exchange() -> None:
                try:
                    if process.stdin is None or process.stdout is None:
                        raise OSError("Worker pipe unavailable")
                    process.stdin.write(request)
                    process.stdin.flush()
                    response = process.stdout.readline(MAX_PACKET_BYTES + 1)
                    if not response or len(response) > MAX_PACKET_BYTES or not response.endswith(b"\n"):
                        raise OSError("Worker stopped or output limit exceeded")
                    outcome.append(response)
                except (OSError, ValueError) as error:
                    outcome.append(error)
                finally:
                    done.set()
            thread = threading.Thread(target=exchange, daemon=True)
            thread.start()
            while not done.wait(0.02):
                if guard is not None and guard.cancelled():
                    raise ExecutionStopped("Operation cancelled or source document changed")
                if time.monotonic() >= deadline:
                    raise ExecutionStopped("Operation time limit reached")
            if guard is not None and guard.cancelled():
                raise ExecutionStopped("Operation cancelled or source document changed")
            raw = outcome[0]
            if isinstance(raw, Exception):
                raise ExecutionStopped("Worker stopped; no result was applied") from raw
            response = json.loads(raw)
            if not response.get("ok"):
                error = response.get("error", {})
                if error.get("type") == "regex":
                    raise re.error(error["message"], error.get("pattern"), error.get("pos"))
                if error.get("type") == "value":
                    raise ValueError(error["message"])
                if error.get("type") == "index":
                    raise IndexError(error["message"])
                if error.get("type") == "paragraph":
                    from editor.paragraph_splitter import ParagraphSplitError
                    raise ParagraphSplitError(error["message"], error.get("values"))
                if error.get("type") == "dictionary":
                    from editor.paragraph_insert_rules import (
                        ParagraphInsertDictionaryError,
                    )
                    raise ParagraphInsertDictionaryError(error["message"])
                raise ExecutionStopped(error.get("message", "Worker failed"))
            return decode(response["value"])
        except (OSError, ValueError, re.error, KeyError, RecursionError):
            self.close()
            raise
        finally:
            if thread is not None:
                thread.join(timeout=2)
            if guard is not None:
                guard.close()
            self.lock.release()


BROKER = WorkerBroker()
atexit.register(BROKER.close)


def isolated_search(function: Callable) -> Callable:
    signature = inspect.signature(function)
    @wraps(function)
    def run(self, *args, **kwargs):
        if IN_WORKER:
            return function(self, *args, **kwargs)
        values = signature.bind(self, *args, **kwargs).arguments
        options = values.get("options")
        if (len(values.get("search_text", "")) > MAX_PATTERN_CHARS
                or len(getattr(options, "exclusion_text", "")) > MAX_PATTERN_CHARS
                or len(values.get("replace_text", "")) > MAX_REPLACEMENT_CHARS):
            raise ExecutionStopped("Pattern or replacement text limit reached")
        return BROKER.call("search", function.__name__, args, kwargs,
                           guard_factory=getattr(self, "operation_guard", None))
    return run


def isolated_macro(function: Callable) -> Callable:
    @wraps(function)
    def run(self, *args, **kwargs):
        if IN_WORKER or getattr(self, "custom_search_engine", False):
            return function(self, *args, **kwargs)
        return BROKER.call("macro", function.__name__, args, kwargs, timeout=MACRO_TIMEOUT,
                           guard_factory=getattr(self, "operation_guard", None))
    return run


def isolated_preparation(function: Callable) -> Callable:
    @wraps(function)
    def run(model, *, _operation_guard: GuardFactory | None = None):
        if IN_WORKER:
            return function(model)
        return BROKER.call("macro_prepare", "prepare", (model,), {}, guard_factory=_operation_guard)
    return run


def isolated_dictionary(function: Callable) -> Callable:
    @wraps(function)
    def run(*args, **kwargs):
        if IN_WORKER:
            return function(*args, **kwargs)
        from editor.paragraph_insert_rules import ParagraphInsertDictionaryError
        from editor.paragraph_splitter import (
            ParagraphInsertLintResult,
            ParagraphSplitError,
        )
        try:
            return BROKER.call("dictionary", function.__name__, args, kwargs)
        except ExecutionStopped as error:
            if function.__name__ == "load_paragraph_insert_rule_book":
                raise ParagraphInsertDictionaryError(str(error)) from error
            if function.__name__ == "lint_paragraph_insertion":
                return ParagraphInsertLintResult(False, "paragraph_split.dictionary_error", {"error": str(error)})
            raise ParagraphSplitError("paragraph_split.dictionary_error", {"error": str(error)}) from error
    return run
