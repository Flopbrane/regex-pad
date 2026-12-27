"""Exercise the 3.14 entry points with stubs; never run PyInstaller."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PyInstaller.config import CONF

import security_checks

ROOT = Path(__file__).resolve().parents[1]


def wrapper_fixture(tmp_path: Path) -> tuple[Path, Path]:
    if not (ROOT / "build314.ps1").is_file():
        pytest.skip("Optional local Python 3.14 validation entry is not included")
    shutil.copy2(ROOT / "build314.ps1", tmp_path / "build314.ps1")
    # Only record delegation. No application build, audit or install is run.
    (tmp_path / "build312.ps1").write_text('''param(
        $PythonExecutable, $DistSubdirectory, $SpecFileName, $RequirementsFileName,
        [switch] $SkipWordPressRuntime, $WordPressRuntimeDirectory)
        $PSBoundParameters | ConvertTo-Json | Set-Content -LiteralPath $env:REGEXPAD_314_TEST_RESULT -Encoding utf8
        ''', encoding="utf-8")
    python = tmp_path / "python314-fixture.ps1"
    python.write_text('''param($c)
        '{"major":3,"minor":14,"version":"3.14.fixture","executable":"fixture-python"}'
        $global:LASTEXITCODE = 0
        ''', encoding="utf-8")
    return python, tmp_path / "delegated.json"


def invoke_wrapper(tmp_path: Path, python: Path, result_path: Path, arguments: str = "") -> subprocess.CompletedProcess[str]:
    shell = shutil.which("pwsh")
    assert shell
    environment = os.environ.copy()
    environment.update(REGEXPAD_314_TEST_WRAPPER=str(tmp_path / "build314.ps1"),
                       REGEXPAD_314_TEST_PYTHON=str(python), REGEXPAD_314_TEST_RESULT=str(result_path))
    return subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command",
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
        "& $env:REGEXPAD_314_TEST_WRAPPER -PythonExecutable $env:REGEXPAD_314_TEST_PYTHON " + arguments],
        env=environment, capture_output=True, encoding="utf-8", timeout=20, check=False)


def test_wrapper_selects_314_spec_requirements_and_separate_output(tmp_path: Path) -> None:
    python, result_path = wrapper_fixture(tmp_path)
    result = invoke_wrapper(tmp_path, python, result_path)
    assert result.returncode == 0, result.stdout + result.stderr
    passed = json.loads(result_path.read_text(encoding="utf-8-sig"))
    assert passed["PythonExecutable"] == str(python)
    assert passed["DistSubdirectory"] == "py314"
    assert passed["SpecFileName"] == "regex-pad314.spec"
    assert passed["RequirementsFileName"] == "requirements_314.txt"
    assert passed["SkipWordPressRuntime"]["IsPresent"] is False
    assert "fixture-python" in result.stdout


def test_wrapper_forwards_runtime_options(tmp_path: Path) -> None:
    python, result_path = wrapper_fixture(tmp_path)
    result = invoke_wrapper(tmp_path, python, result_path,
        '-SkipWordPressRuntime -DistSubdirectory py314-rc1 -WordPressRuntimeDirectory "fixture runtime"')
    assert result.returncode == 0, result.stdout + result.stderr
    passed = json.loads(result_path.read_text(encoding="utf-8-sig"))
    assert passed["SkipWordPressRuntime"]["IsPresent"] is True
    assert passed["DistSubdirectory"] == "py314-rc1"
    assert passed["WordPressRuntimeDirectory"] == "fixture runtime"


@pytest.mark.parametrize("fault", ["wrong-python", "missing-python", "shared-output"])
def test_wrapper_stops_before_delegation_on_wrong_target(tmp_path: Path, fault: str) -> None:
    python, result_path = wrapper_fixture(tmp_path)
    if fault == "wrong-python":
        python.write_text('param($c)\n\'{"major":3,"minor":12,"version":"3.12.fixture"}\'\n$global:LASTEXITCODE=0', encoding="utf-8")
    elif fault == "missing-python":
        python.unlink()
    arguments = "-DistSubdirectory security-312" if fault == "shared-output" else ""
    result = invoke_wrapper(tmp_path, python, result_path, arguments)
    assert result.returncode != 0
    assert not result_path.exists()


def test_wrapper_probes_real_running_interpreter_before_delegation(tmp_path: Path) -> None:
    _python, result_path = wrapper_fixture(tmp_path)
    result = invoke_wrapper(tmp_path, Path(sys.executable), result_path)
    if sys.version_info[:2] == (3, 14):
        assert result.returncode == 0, result.stdout + result.stderr
        passed = json.loads(result_path.read_text(encoding="utf-8-sig"))
        assert passed["PythonExecutable"] == sys.executable
    else:
        assert result.returncode != 0
        assert "requires Python 3.14" in result.stderr
        assert not result_path.exists()


@pytest.mark.parametrize("version, shared_output", [((3, 12), False), ((3, 14), True), ((3, 14), False)])
def test_spec_checks_python_output_and_delegates_shared_collection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: tuple[int, int], shared_output: bool,
) -> None:
    (tmp_path / "regex-pad.spec").write_text("shared_collection_called = True\n", encoding="utf-8")
    monkeypatch.setitem(CONF, "distpath", str(tmp_path / "dist" / ("" if shared_output else "py314")))
    source = (ROOT / "regex-pad314.spec").read_text(encoding="utf-8")
    namespace: dict[str, object] = {"SPECPATH": str(tmp_path)}
    with monkeypatch.context() as context:
        context.setattr(sys, "version_info", version)
        if version != (3, 14) or shared_output:
            with pytest.raises(RuntimeError):
                exec(compile(source, "regex-pad314.spec", "exec"), namespace)  # noqa: S102 - no real builders
            assert "shared_collection_called" not in namespace
        else:
            exec(compile(source, "regex-pad314.spec", "exec"), namespace)  # noqa: S102 - stub shared spec
            assert namespace["shared_collection_called"] is True


def test_gate_uses_selected_requirements_and_interpreter(tmp_path: Path) -> None:
    selected = tmp_path / "requirements_314.txt"
    commands = dict(security_checks.check_commands(tmp_path, None, selected))
    assert commands["requirements-audit"][commands["requirements-audit"].index("-r") + 1] == str(selected)
    assert commands["pyright"][commands["pyright"].index("--pythonpath") + 1] == sys.executable
    assert commands["pyright"][commands["pyright"].index("--pythonversion") + 1] == f"{sys.version_info.major}.{sys.version_info.minor}"


def test_gate_pins_audit_environment_to_running_interpreter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "wrong-venv")
    monkeypatch.setenv("PIPAPI_PYTHON_LOCATION", "wrong-python")
    monkeypatch.setattr(security_checks, "version", lambda name: "6.12.2")
    monkeypatch.setattr(security_checks, "check_commands", lambda *args: [("audit", ["fixture"])] )
    captured = []

    def audit(command, **kwargs):
        captured.append(kwargs["env"])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(security_checks.subprocess, "run", audit)
    assert security_checks.run_checks(tmp_path, requirements_file=Path("requirements_314.txt")) == 0
    assert captured[0]["PIPAPI_PYTHON_LOCATION"] == sys.executable
    if sys.prefix != sys.base_prefix:
        assert captured[0]["VIRTUAL_ENV"] == sys.prefix
    assert os.environ["VIRTUAL_ENV"] == "wrong-venv"
    result = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert result["requirements_file"] == str(ROOT / "requirements_314.txt")
