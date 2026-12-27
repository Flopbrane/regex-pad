"""Fail closed before packaging; keep audit results separate from app data."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from preview.wordpress_runtime import _npm_cli, find_node


def check_commands(
    report_dir: Path, runtime_root: Path | None,
    requirements_file: Path = Path("requirements_dev.txt"),
) -> list[tuple[str, list[str]]]:
    python = sys.executable
    audit = [python, "-m", "pip_audit", "--strict", "--progress-spinner", "off",
             "--timeout", "15", "--cache-dir", str(report_dir / "audit-cache"), "-f", "json"]
    commands = [
        ("pip-check", [python, "-m", "pip", "check"]),
        ("environment-audit", [*audit, "-o", str(report_dir / "environment-audit.json")]),
        ("requirements-audit", [*audit, "--disable-pip", "--no-deps", "-r", str(requirements_file),
                                "-o", str(report_dir / "requirements-audit.json")]),
        ("ruff", [python, "-m", "ruff", "check", "."]),
        ("pyright", [python, "-m", "pyright", "--pythonpath", python,
                     "--pythonversion", f"{sys.version_info.major}.{sys.version_info.minor}"]),
        ("bandit", [python, "-m", "bandit", "-r", "app_logging", "dialogs", "editor", "fileio", "links",
                    "localization", "macro", "preview", "search", "settings", "main.py", "portable_runtime.py",
                    "module_cleaner.py", "module_installer.py", "security_checks.py", "-ll", "-f", "json",
                    "-x", "preview/verify_preview_modes.py,preview/verify_wordpress_preview.py",
                    "-o", str(report_dir / "bandit.json")]),
        ("pytest", [python, "-m", "pytest", "tests", "-q", "--tb=short"]),
    ]
    if runtime_root is not None:
        node = find_node(runtime_root, include_installed=False)
        npm = _npm_cli(node) if node else None
        if node is None or npm is None or not (runtime_root / "package-lock.json").is_file():
            raise ValueError("A portable Node, npm and package-lock.json are required for the runtime audit")
        commands.append(("npm-audit", [str(node), str(npm), "audit", "--prefix", str(runtime_root),
                                       "--omit=dev", "--audit-level=low", "--ignore-scripts", "--json"]))
    return commands


def run_checks(
    report_dir: Path, runtime_root: Path | None = None, *, npm_only: bool = False,
    requirements_file: Path = Path("requirements_dev.txt"),
) -> int:
    report_dir = report_dir.resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, object] = {}
    packages = {}
    for name in ("PySide6", "PySide6_Addons", "PySide6_Essentials", "shiboken6", "Pillow", "pyinstaller"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    results["environment"] = {"python": sys.version, "executable": sys.executable, "packages": packages}
    if not requirements_file.is_absolute():
        requirements_file = Path(__file__).resolve().parent / requirements_file
    results["requirements_file"] = str(requirements_file)
    # pip-audit does not cover the Qt/native advisory. Hold affected builds even
    # when Python package advisories happen to report zero findings.
    qt_versions = [packages[name] for name in ("PySide6", "PySide6_Addons", "PySide6_Essentials", "shiboken6")]
    qt_ok = len(set(qt_versions)) == 1 and qt_versions[0] is not None
    if qt_ok:
        try:
            qt_ok = tuple(int(part) for part in str(qt_versions[0]).split(".")[:3]) >= (6, 12, 2)
        except ValueError:
            qt_ok = False
    failed = not qt_ok and not npm_only
    results["qt_native_advisory"] = "PASS" if qt_ok else "HOLD: affected or inconsistent Qt; review CVE-2026-124650"
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    # Audit this interpreter even when the invoking shell has another venv active.
    environment["PIPAPI_PYTHON_LOCATION"] = sys.executable
    if sys.prefix != sys.base_prefix:
        environment["VIRTUAL_ENV"] = sys.prefix
    else:
        environment.pop("VIRTUAL_ENV", None)
    try:
        commands = check_commands(report_dir, runtime_root, requirements_file)
        if npm_only:
            if runtime_root is None:
                raise ValueError("--npm-only requires --runtime-root")
            commands = [item for item in commands if item[0] == "npm-audit"]
        for name, command in commands:
            print(f"Checking {name}...", flush=True)
            try:
                with (report_dir / f"{name}.log").open("w", encoding="utf-8") as output:
                    result = subprocess.run(command, cwd=Path(__file__).resolve().parent,
                                            env=environment, stdout=output, stderr=subprocess.STDOUT,
                                            timeout=1200, check=False)
                results[name] = result.returncode
                failed = failed or result.returncode != 0
            except (OSError, subprocess.SubprocessError) as error:
                results[name] = type(error).__name__
                failed = True
    except (OSError, ValueError) as error:
        results["setup"] = str(error)
        failed = True
    results["status"] = "HOLD" if failed else "PASS"
    results["limits"] = "Python/Qt checks do not replace Python, PHP, WordPress, Node and packaged GUI review."
    result_name = "runtime-result.json" if npm_only else "result.json"
    (report_dir / result_name).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"Security checks: {results['status']} ({report_dir})", flush=True)
    return int(failed)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", type=Path, default=Path("install_records/security-gate"))
    parser.add_argument("--runtime-root", type=Path)
    parser.add_argument("--npm-only", action="store_true")
    parser.add_argument("--requirements-file", type=Path, default=Path("requirements_dev.txt"))
    arguments = parser.parse_args()
    raise SystemExit(run_checks(arguments.report_dir, arguments.runtime_root, npm_only=arguments.npm_only,
                                requirements_file=arguments.requirements_file))


if __name__ == "__main__":
    main()
