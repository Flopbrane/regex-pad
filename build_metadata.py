"""Create optional Windows version resources and label local build documents."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)


def version_resource(version: str) -> VSVersionInfo:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-rc(?:\.(\d+))?)?", version)
    if not match:
        raise ValueError("Expected major.minor.patch or major.minor.patch-rc[.number]")
    numbers = tuple(int(value or 0) for value in match.groups())
    if any(value > 65535 for value in numbers):
        raise ValueError("Windows version components must be at most 65535")
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, mask=0x3f,
                          flags=2 if "-rc" in version else 0, OS=0x40004, fileType=1,
                          subtype=0, date=(0, 0)),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "Regex-Pad " + version),
            StringStruct("FileVersion", version), StringStruct("ProductVersion", version),
            StringStruct("ProductName", "Regex-Pad"), StringStruct("OriginalFilename", "regex-pad.exe"),
        ])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])],
    )


def label_distribution(root: Path, version: str, qt_warning: bool, checks_not_run: bool = False) -> None:
    """Only label newly copied output; never edit maintained source documents."""
    version_resource(version)  # Validate before modifying anything.
    paths = [root / name for name in ("readme.txt", "readme_jp.txt", "howtouse.txt", "howtouse_jp.txt")]
    if any(not path.is_file() for path in paths):
        raise ValueError("Complete distribution documentation is required")
    for path in paths:
        lines = path.read_text(encoding="utf-8-sig").splitlines(keepends=True)
        for index, line in enumerate(lines[:6]):
            lines[index] = re.sub(r"Ver\.\d+\.\d+\.\d+(?:-rc(?:\.\d+)?)?", "Ver." + version, line)
        notice = f"Local build: Ver.{version}. Packaged-app acceptance is pending.\n"
        if qt_warning:
            notice += "Known Qt advisory accepted for local Python 3.12 use; Qt is not patched.\n"
        if checks_not_run:
            notice += "Build-time source tests and dependency audits were not run by this packaging entry.\n"
        path.write_text(notice + "".join(lines), encoding="utf-8")
    (root / "BUILD_INFO.json").write_text(json.dumps({
        "version": version, "local_build_only": qt_warning,
        "known_qt_advisory_accepted": qt_warning, "packaged_app_acceptance": "UNVERIFIED",
        "security_checks": "NOT_RUN" if checks_not_run else "see separate build audit record",
    }, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--resource", type=Path)
    parser.add_argument("--distribution", type=Path)
    parser.add_argument("--qt-warning", action="store_true")
    parser.add_argument("--checks-not-run", action="store_true")
    arguments = parser.parse_args()
    resource = version_resource(arguments.version)
    if arguments.resource:
        arguments.resource.parent.mkdir(parents=True, exist_ok=True)
        arguments.resource.write_text(str(resource), encoding="utf-8")
    if arguments.distribution:
        label_distribution(arguments.distribution, arguments.version, arguments.qt_warning, arguments.checks_not_run)


if __name__ == "__main__":
    main()
