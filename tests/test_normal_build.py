"""Public packaging preflight works without optional local validation scripts."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("minor, expected", [(12, 0), (14, 1)])
def test_normal_build_defaults_and_python_guard(tmp_path: Path, minor: int, expected: int) -> None:
    source = (ROOT / "build.ps1").read_text(encoding="utf-8")
    assert 'build312.ps1' not in source and 'build314.ps1' not in source
    assert ' -m security_checks ' not in source
    # Run the real public preflight/defaults without invoking a builder.
    prefix = source.split("\nfunction Assert-DistributionNotRunning", 1)[0]
    prefix += '\n@{PythonExecutable=$PythonExe;DistSubdirectory=$DistSubdirectory;BuildVersion=$BuildVersion} | ConvertTo-Json | Set-Content -LiteralPath $env:BUILD_TEST_RESULT -Encoding utf8'
    (tmp_path / "build.ps1").write_text(prefix, encoding="utf-8")
    python = tmp_path / "python-fixture.ps1"
    python.write_text('param($c)\n\'{"major":3,"minor":' + str(minor) +
        ',"version":"fixture"}\'\n$global:LASTEXITCODE=0', encoding="utf-8")
    output = tmp_path / "result.json"
    environment = os.environ.copy()
    environment.update(BUILD_TEST_SCRIPT=str(tmp_path / "build.ps1"), BUILD_TEST_PYTHON=str(python),
                       BUILD_TEST_RESULT=str(output))
    shell = shutil.which("pwsh")
    assert shell
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command",
        ("[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
         "& $env:BUILD_TEST_SCRIPT -PythonExecutable $env:BUILD_TEST_PYTHON")],
        env=environment, capture_output=True, encoding="utf-8", check=False, timeout=20)
    assert (result.returncode == 0) == (expected == 0), result.stdout + result.stderr
    if expected:
        assert not output.exists()
        return
    arguments = json.loads(output.read_text(encoding="utf-8-sig"))
    assert arguments["BuildVersion"] == "1.14.2-rc"
    assert arguments["DistSubdirectory"] == "v1_14_2-rc312"
