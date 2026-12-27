"""Offline tests for runtime bounds and preservation on failed preparation."""

import io
import json
import threading
import zipfile
from http.client import HTTPMessage
from pathlib import Path
from urllib.request import Request

import pytest

import security_checks
from preview import download_policy, wordpress_runtime


@pytest.mark.parametrize("url", ["file:///tmp/data", "http://wordpress.org/latest.zip",
                                 "https://example.com/file", "https://user@nodejs.org/file",
                                 "https://nodejs.org:444/file"])
def test_untrusted_download_origins_are_rejected(url: str) -> None:
    with pytest.raises(ValueError):
        download_policy.validate_download_url(url)


def test_redirect_policy_rechecks_destination() -> None:
    with pytest.raises(ValueError):
        download_policy.DownloadRedirect().redirect_request(
            Request("https://wordpress.org/latest.zip"), io.BytesIO(), 302, "", HTTPMessage(), "http://127.0.0.1/",
        )


@pytest.mark.parametrize("name", ["../escape", "/absolute", "C:/outside", "folder/../../escape", "..\\escape"])
def test_archive_paths_cannot_escape(tmp_path: Path, name: str) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, "fixture")
    with zipfile.ZipFile(buffer) as archive, pytest.raises(ValueError):
        download_policy.validate_archive(archive, tmp_path)
    assert not list(tmp_path.iterdir())


def test_archive_expansion_limit_is_checked_before_extracting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ok", "small fixture")
    monkeypatch.setattr(download_policy, "MAX_ARCHIVE_BYTES", 2)
    with zipfile.ZipFile(buffer) as archive, pytest.raises(ValueError, match="size limit"):
        download_policy.validate_archive(archive, tmp_path)


def test_download_limit_preserves_original_and_removes_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "wordpress.zip"
    path.write_bytes(b"original")
    monkeypatch.setattr(wordpress_runtime, "MAX_DOWNLOAD_BYTES", 2)
    monkeypatch.setattr(wordpress_runtime, "open_download", lambda *a, **k: io.BytesIO(b"large fixture"))
    with pytest.raises(ValueError, match="size or time limit"):
        wordpress_runtime._download("https://wordpress.org/latest.zip", path, threading.Event())
    assert path.read_bytes() == b"original" and not path.with_suffix(".zip.partial").exists()


@pytest.mark.parametrize("cancelled", [False, True])
def test_preparation_failure_preserves_original_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancelled: bool,
) -> None:
    root = tmp_path / "runtime"
    root.mkdir()
    (root / "user-cache").write_bytes(b"keep")
    monkeypatch.setattr(wordpress_runtime, "find_node", lambda path: None)
    def fail(stage: Path, progress, cancel) -> Path:
        stage.mkdir()
        (stage / "partial").write_bytes(b"incomplete")
        if cancelled:
            raise wordpress_runtime.PreparationCancelled()
        raise RuntimeError("fixture install failure")
    monkeypatch.setattr(wordpress_runtime, "_prepare_runtime_contents", fail)
    with pytest.raises((RuntimeError, wordpress_runtime.PreparationCancelled)):
        wordpress_runtime.prepare_runtime(root, lambda stage: None, threading.Event())
    assert (root / "user-cache").read_bytes() == b"keep"
    assert list(tmp_path.iterdir()) == [root]


def test_preparation_publishes_completed_stage_and_preserves_previous_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "runtime"
    root.mkdir()
    (root / "user-cache").write_bytes(b"keep")
    monkeypatch.setattr(wordpress_runtime, "find_node", lambda path: None)
    def prepare(stage: Path, progress, cancel) -> Path:
        stage.mkdir()
        node = stage / "node.exe"
        node.write_bytes(b"complete fixture")
        return node
    monkeypatch.setattr(wordpress_runtime, "_prepare_runtime_contents", prepare)
    node = wordpress_runtime.prepare_runtime(root, lambda stage: None, threading.Event())
    assert node == root / "node.exe" and node.read_bytes() == b"complete fixture"
    previous = list(tmp_path.glob("runtime.previous-*"))
    assert len(previous) == 1 and (previous[0] / "user-cache").read_bytes() == b"keep"
    assert not list(tmp_path.glob(".runtime-prepare-*"))


def test_gate_holds_on_audit_failure_and_affected_qt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(security_checks, "version", lambda name: "6.12.1")
    monkeypatch.setattr(security_checks, "check_commands", lambda *args: [("audit", ["fixture-audit"])])
    def fail(command, **kwargs):
        calls.append(command)
        return security_checks.subprocess.CompletedProcess(command, 1)
    monkeypatch.setattr(security_checks.subprocess, "run", fail)
    assert security_checks.run_checks(tmp_path) == 1
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["status"] == "HOLD" and result["audit"] == 1 and calls


def test_gate_holds_when_service_cannot_be_started(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security_checks, "version", lambda name: "6.12.2")
    monkeypatch.setattr(security_checks, "check_commands", lambda *args: [("audit", ["fixture-audit"])])
    def unavailable(*args, **kwargs):
        raise OSError("fixture unavailable")
    monkeypatch.setattr(security_checks.subprocess, "run", unavailable)
    assert security_checks.run_checks(tmp_path) == 1
    assert json.loads((tmp_path / "result.json").read_text())["audit"] == "OSError"


@pytest.mark.parametrize(("qt_version", "expected"), [("6.12.1", 1), ("6.12.2", 0), ("invalid", 1)])
def test_clean_python_audit_does_not_override_qt_advisory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qt_version: str, expected: int,
) -> None:
    monkeypatch.setattr(security_checks, "version", lambda name: qt_version)
    monkeypatch.setattr(security_checks, "check_commands", lambda *args: [("audit", ["fixture-audit"])])
    monkeypatch.setattr(security_checks.subprocess, "run",
                        lambda command, **kwargs: security_checks.subprocess.CompletedProcess(command, 0))
    assert security_checks.run_checks(tmp_path) == expected


@pytest.mark.parametrize(("python_version", "qt_version", "command_exit", "expected", "status"), [
    ((3, 12), "6.11.2", 0, 0, "PASS_WITH_WARNINGS"),
    ((3, 12), "6.12.1", 0, 0, "PASS_WITH_WARNINGS"),
    ((3, 12), "6.12.2", 0, 0, "PASS"),
    ((3, 12), "6.11.2", 1, 1, "HOLD"),
    ((3, 12), "invalid", 0, 1, "HOLD"),
    ((3, 12), "6.0.0", 0, 1, "HOLD"),
    ((3, 14), "6.12.1", 0, 1, "HOLD"),
])
def test_explicit_local312_qt_warning_preserves_other_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    python_version: tuple[int, int], qt_version: str, command_exit: int, expected: int, status: str,
) -> None:
    monkeypatch.setattr(security_checks, "version", lambda name: qt_version)
    monkeypatch.setattr(security_checks, "check_commands", lambda *args: [
        ("environment-audit", ["fixture-audit"]), ("pytest", ["fixture-pytest"])])
    calls = []

    def check(command, **kwargs):
        calls.append(command)
        return security_checks.subprocess.CompletedProcess(command, command_exit)

    monkeypatch.setattr(security_checks.subprocess, "run", check)
    with monkeypatch.context() as context:
        context.setattr(security_checks.sys, "version_info", python_version)
        assert security_checks.run_checks(tmp_path, allow_known_qt_advisory=True) == expected
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["status"] == status
    assert result["allow_known_qt_advisory"] is True
    assert calls == [["fixture-audit"], ["fixture-pytest"]]
    assert result["pytest"] == command_exit
    if command_exit:
        assert "pytest" in result["hold_reasons"] and "environment-audit" in result["hold_reasons"]
    output = capsys.readouterr().out
    assert f"pytest: {'PASS' if command_exit == 0 else 'HOLD'}" in output
    assert ("Held by:" in output) == bool(result["hold_reasons"])


@pytest.mark.parametrize("shiboken_version", [None, "6.12.1"])
def test_local_qt_exception_rejects_missing_or_inconsistent_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shiboken_version: str | None,
) -> None:
    monkeypatch.setattr(security_checks, "version", lambda name: shiboken_version if name == "shiboken6" else "6.11.2")
    monkeypatch.setattr(security_checks, "check_commands", lambda *args: [])
    with monkeypatch.context() as context:
        context.setattr(security_checks.sys, "version_info", (3, 12))
        assert security_checks.run_checks(tmp_path, allow_known_qt_advisory=True) == 1
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["status"] == "HOLD" and "qt_native_advisory" in result["hold_reasons"]
