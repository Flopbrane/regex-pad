"""Exercise packaging helpers in temporary folders, without running a build."""

from __future__ import annotations

import ast
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def json_selector(root: Path) -> Callable[[], list[tuple[str, str]]]:
    tree = ast.parse((PROJECT_ROOT / "regex-pad.spec").read_text(encoding="utf-8"))
    # JSON収集関数が参照するパス判定も、実際のspecから読み込みます。
    helper_names = {"_is_marker_data_path", "_project_json_datas"}
    definitions: list[ast.stmt] = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                                   and node.name in helper_names]
    namespace: dict[str, object] = {"PROJECT_ROOT": root, "Path": Path}
    exec(compile(ast.Module(body=definitions, type_ignores=[]), "<spec helper>", "exec"), namespace)  # noqa: S102
    return cast(Callable[[], list[tuple[str, str]]], namespace["_project_json_datas"])


def run_build_helper(name: str, call: str, **paths: Path) -> subprocess.CompletedProcess[str]:
    shell = shutil.which("pwsh")
    assert shell is not None, "PowerShell 7 is required to test Windows build helpers"
    environment = os.environ.copy()
    environment["REGEXPAD_TEST_BUILD_SCRIPT"] = str(PROJECT_ROOT / "build.ps1")
    environment["REGEXPAD_TEST_FUNCTION"] = name
    environment.update({"REGEXPAD_TEST_" + key: str(path) for key, path in paths.items()})
    # Parse the script and define only the requested helper. Never dot-source or
    # run build.ps1: its top-level body invokes PyInstaller and modifies dist.
    script = r'''
$ErrorActionPreference = 'Stop'
# Match Python's explicit decoder even when the caller uses a legacy console.
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    $env:REGEXPAD_TEST_BUILD_SCRIPT, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count -gt 0) { throw ($parseErrors | Out-String) }
$definitions = @($ast.FindAll({param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $node.Name -eq $env:REGEXPAD_TEST_FUNCTION
}, $false))
if ($definitions.Count -ne 1) { throw 'Expected one build helper' }
. ([scriptblock]::Create($definitions[0].Extent.Text))
'''
    return subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script + call],
                          env=environment, capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)


def test_build_helper_decodes_japanese_error_from_legacy_console(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A CP932 console must not corrupt the captured failure diagnostics."""
    original_run = subprocess.run

    def run_with_legacy_console(arguments: list[str], **kwargs):
        arguments = list(arguments)
        arguments[-1] = "[Console]::OutputEncoding = [System.Text.Encoding]::GetEncoding(932);\n" + arguments[-1]
        return original_run(arguments, **kwargs)

    monkeypatch.setattr(subprocess, "run", run_with_legacy_console)
    result = run_build_helper("Copy-ReleaseDocumentation", "throw '配布文書の検査エラー'")
    assert result.returncode != 0
    assert "配布文書の検査エラー" in result.stderr


@pytest.fixture
def json_tree(tmp_path: Path) -> tuple[Path, set[str]]:
    allowed = {"resources/app_text_ja.json", "dictionaries/html_dict.json",
               "macro/macro_format_v1.json", "analysis_cases/evidence.json",
               "analysis_cases/config.json", "linter_modification_manifest.json"}
    excluded = {"config.json", "settings.json", "color_presets.json", "shortcutkey_ref.json",
                "tests/settings.json", "tests/fixtures/case.json", "tests/data/contract.json",
                "sample/article.json", "test_sample/article.json", "autosave/session.json",
                ".depricated/old.json", "table-update-backup-20261207/resources/app_text_ja.json",
                "table-update-backup-20261207/config.json", "dist/app/config.json",
                "build/work.json", "user_dictionaries/personal.json", "macro/preset_json_files/personal.json"}
    root = tmp_path / "source"
    for name in allowed | excluded:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"name": name}), encoding="utf-8")
    return root, allowed


def test_spec_excludes_user_test_and_backup_json_but_keeps_linter_evidence(
    json_tree: tuple[Path, set[str]],
) -> None:
    root, allowed = json_tree
    collected = {source for source, _destination in json_selector(root)()}
    assert collected == allowed


@pytest.mark.parametrize("fault", ["none", "missing", "corrupted"])
def test_powershell_json_verification_agrees_with_spec_selection(
    tmp_path: Path, json_tree: tuple[Path, set[str]], fault: str,
) -> None:
    root, _allowed = json_tree
    output = tmp_path / "bundle"
    for source, destination in json_selector(root)():
        target = output / destination / Path(source).name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / source, target)
    selected = output / "resources/app_text_ja.json"
    if fault == "missing":
        selected.unlink()
    elif fault == "corrupted":
        selected.write_text("{}", encoding="utf-8")
    result = run_build_helper("Assert-ProjectJsonFilesBundled",
                              "Assert-ProjectJsonFilesBundled -SourceRoot $env:REGEXPAD_TEST_SOURCE -DestinationRoot $env:REGEXPAD_TEST_OUTPUT",
                              SOURCE=root, OUTPUT=output)
    assert (result.returncode == 0) == (fault == "none"), result.stdout + result.stderr
    if fault != "none":
        assert "project JSON" in result.stderr


def test_portable_path_rewrite_retains_link_settings_and_external_executable(tmp_path: Path) -> None:
    root = tmp_path / "source"
    root.mkdir()
    config = tmp_path / "config.json"
    settings = {"macro_folder": str(root / "macro/preset_json_files"),
                "user_dictionary_folder": str(root / "user_dictionaries"),
                "link_site_domains": ["example.com", "www.example.com"],
                "link_include_subdomains": True, "link_warn_external_target": True,
                "wp_converter_executable": "../wp-conv/wp-converter.exe"}
    config.write_text(json.dumps(settings), encoding="utf-8")
    result = run_build_helper("Set-PortableProjectPaths",
                              "Set-PortableProjectPaths -ConfigPath $env:REGEXPAD_TEST_CONFIG -SourceRoot $env:REGEXPAD_TEST_SOURCE",
                              SOURCE=root, CONFIG=config)
    assert result.returncode == 0, result.stdout + result.stderr
    copied = json.loads(config.read_text(encoding="utf-8-sig"))
    assert copied == settings | {"macro_folder": "", "user_dictionary_folder": "user_dictionaries"}


def release_documents(root: Path) -> None:
    files = ["readme.txt", "readme_jp.txt", "howtouse.txt", "howtouse_jp.txt", "LICENSE", "LICENSE.txt", "SOURCE_CODE.md",
             "README.md", "README_jp.md", "THIRD_PARTY_NOTICES.md",
             "release_notes_draft.md", "docs/LINKS.md", "docs_jp/LINKS.md", "docs/LINK_COMPATIBILITY.md", "docs/PREVIEW_GUIDE.md"]
    licenses = ["qt-for-python/LGPL-3.0-only.txt", "qt-for-python/GPL-3.0-only.txt",
                "qt-for-python/GPL-2.0-only.txt", "qt-for-python/LicenseRef-Qt-Commercial.txt",
                "qt-for-python/SOURCES.md", "qt-virtual-keyboard/OpenWnn-NOTICE.txt",
                "qt-virtual-keyboard/PinyinIME-NOTICE.txt", "qt-virtual-keyboard/TCIME-COPYING.txt",
                "qt-virtual-keyboard/SOURCES.md"]
    for name in [*files, *("LICENSES/" + name for name in licenses)]:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("release fixture: " + name, encoding="utf-8")


@pytest.mark.parametrize("missing_guide", [False, True])
def test_release_document_copy_includes_new_guides_and_release_notes(tmp_path: Path, missing_guide: bool) -> None:
    root, output = tmp_path / "source", tmp_path / "output"
    release_documents(root)
    output.mkdir()
    if missing_guide:
        (root / "docs_jp/LINKS.md").unlink()
    result = run_build_helper("Copy-ReleaseDocumentation",
                              "Copy-ReleaseDocumentation -SourceRoot $env:REGEXPAD_TEST_SOURCE -DestinationRoot $env:REGEXPAD_TEST_OUTPUT",
                              SOURCE=root, OUTPUT=output)
    assert (result.returncode == 0) != missing_guide, result.stdout + result.stderr
    if missing_guide:
        assert not list(output.iterdir())  # Validate the complete set before copying.
    else:
        for name in ("readme.txt", "readme_jp.txt", "howtouse.txt", "howtouse_jp.txt", "LICENSE.txt",
                     "release_notes_draft.md", "docs/LINKS.md", "docs_jp/LINKS.md", "docs/LINK_COMPATIBILITY.md"):
            assert (output / name).read_bytes() == (root / name).read_bytes()


def qt_probe() -> str:
    script = (PROJECT_ROOT / "build.ps1").read_text(encoding="utf-8")
    match = re.search(r"\$ProbeCode = @'\n(.*?)\n'@", script, re.DOTALL)
    assert match is not None
    return match[1]


@pytest.mark.parametrize("backend", ["qschannelbackend.dll", "qopensslbackend.dll", "qcertonlybackend.dll"])
def test_frozen_dll_probe_requires_network_and_a_tls_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backend: str,
) -> None:
    internal = tmp_path / "_internal"
    tls = internal / "PySide6/plugins/tls"
    tls.mkdir(parents=True)
    (tls / backend).touch()
    loaded: list[Path] = []
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: loaded.append(Path(name)))
    monkeypatch.setattr(os, "add_dll_directory", lambda directory: object())
    monkeypatch.setattr(sys, "argv", ["probe", str(internal)])
    if backend == "qcertonlybackend.dll":
        with pytest.raises(RuntimeError, match="No bundled TLS transport"):
            exec(qt_probe(), {})  # noqa: S102 - Only the DLL probe, with DLL loading mocked.
    else:
        exec(qt_probe(), {})  # noqa: S102
        assert internal / "PySide6/QtNetwork.pyd" in loaded
        assert internal / "PySide6/Qt6Network.dll" in loaded
        assert tls / backend in loaded


def test_frozen_dll_probe_fails_on_network_dependency_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def load(name: str) -> None:
        if Path(name).name == "QtNetwork.pyd":
            raise OSError("simulated missing network dependency")

    monkeypatch.setattr(ctypes, "WinDLL", load)
    monkeypatch.setattr(os, "add_dll_directory", lambda directory: object())
    monkeypatch.setattr(sys, "argv", ["probe", str(tmp_path)])
    with pytest.raises(OSError, match="missing network dependency"):
        exec(qt_probe(), {})  # noqa: S102


@pytest.mark.parametrize("name", ["help/index.html", "help/css/help_style.css", "wordpress_preview/bridge.mjs", "icons/app.ico"])
@pytest.mark.parametrize("fault", ["missing", "corrupted"])
def test_non_json_resource_verification_detects_omissions(tmp_path: Path, name: str, fault: str) -> None:
    source, output = tmp_path / "source", tmp_path / "output"
    path = source / name
    path.parent.mkdir(parents=True)
    path.write_bytes(b"required static data")
    shutil.copytree(source, output)
    if fault == "missing":
        (output / name).unlink()
    else:
        (output / name).write_bytes(b"incomplete")
    result = run_build_helper("Assert-ResourceFilesCopied",
                              "Assert-ResourceFilesCopied -SourcePath $env:REGEXPAD_TEST_SOURCE -DestinationPath $env:REGEXPAD_TEST_OUTPUT",
                              SOURCE=source, OUTPUT=output)
    assert result.returncode != 0
    assert "resource" in result.stderr
    assert path.read_bytes() == b"required static data"


def test_non_json_verification_keeps_marker_exclusions(tmp_path: Path) -> None:
    source, output = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    output.mkdir()
    (source / "bridge.mjs").write_bytes(b"script")
    (output / "bridge.mjs").write_bytes(b"script")
    for name in ("private.txt.marker.json", "marker/private.json", "marker-install-backup-test/personal.json"):
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"private")
    result = run_build_helper("Assert-ResourceFilesCopied",
                              "Assert-ResourceFilesCopied -SourcePath $env:REGEXPAD_TEST_SOURCE -DestinationPath $env:REGEXPAD_TEST_OUTPUT",
                              SOURCE=source, OUTPUT=output)
    assert result.returncode == 0, result.stdout + result.stderr


def spec_documentation_namespace() -> dict[str, object]:
    tree = ast.parse((PROJECT_ROOT / "regex-pad.spec").read_text(encoding="utf-8"))
    names = {"RELEASE_DOCUMENT_FILES", "RELEASE_DOCUMENT_FOLDERS", "PRIVATE_RELEASE_DOCUMENT_NAMES"}
    definitions: list[ast.stmt] = [node for node in tree.body
                   if (isinstance(node, ast.FunctionDef) and node.name in {"_copy_release_documentation", "_is_private_release_document"})
                   or (isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in names for target in node.targets))]
    namespace: dict[str, object] = {"Path": Path, "shutil": shutil, "hashlib": hashlib}
    exec(compile(ast.Module(body=definitions, type_ignores=[]), "<spec documentation helper>", "exec"), namespace)  # noqa: S102
    return namespace


@pytest.mark.parametrize("missing", [None, "howtouse_jp.txt", "LICENSE.txt"])
def test_direct_spec_document_copy_is_complete_and_checks_before_copying(tmp_path: Path, missing: str | None) -> None:
    source, output = tmp_path / "source", tmp_path / "output"
    release_documents(source)
    output.mkdir()
    namespace = spec_documentation_namespace()
    copy_documents = cast(Callable[[Path, Path], None], namespace["_copy_release_documentation"])
    if missing is not None:
        (source / missing).unlink()
        with pytest.raises(RuntimeError, match="Required release document"):
            copy_documents(source, output)
        assert not list(output.iterdir())
    else:
        copy_documents(source, output)
        for path in source.rglob("*"):
            if path.is_file():
                assert (output / path.relative_to(source)).read_bytes() == path.read_bytes()


def test_spec_and_powershell_release_document_lists_agree() -> None:
    namespace = spec_documentation_namespace()
    script = (PROJECT_ROOT / "build.ps1").read_text(encoding="utf-8")
    for variable, constant in (("DocumentFiles", "RELEASE_DOCUMENT_FILES"), ("DocumentFolders", "RELEASE_DOCUMENT_FOLDERS")):
        match = re.search(r"\$" + variable + r"\s*=\s*@\((.*?)\)", script, re.DOTALL)
        assert match is not None
        assert set(re.findall(r'"([^"\n]+)"', match[1])) == set(cast(tuple[str, ...], namespace[constant]))


@pytest.mark.parametrize("backend", ["powershell", "spec"])
def test_private_work_records_are_never_copied_and_sources_remain(tmp_path: Path, backend: str) -> None:
    source, output = tmp_path / "source", tmp_path / "output"
    release_documents(source)
    output.mkdir()
    private = (source / "SCRIPT_STEPS.md", source / "docs/SECURITY_CHECKS.md",
               source / "docs/SECURITY_CHECKS.md.bak", source / "docs/SECURITY.md")
    for path in private:
        path.write_text("private fixture", encoding="utf-8")
    if backend == "powershell":
        result = run_build_helper("Copy-ReleaseDocumentation",
            "Copy-ReleaseDocumentation -SourceRoot $env:REGEXPAD_TEST_SOURCE -DestinationRoot $env:REGEXPAD_TEST_OUTPUT",
            SOURCE=source, OUTPUT=output)
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        function = cast(Callable[[Path, Path], None], spec_documentation_namespace()["_copy_release_documentation"])
        function(source, output)
    for path in private:
        assert path.read_text(encoding="utf-8") == "private fixture"
        assert not (output / path.relative_to(source)).exists()
    assert (output / "docs/PREVIEW_GUIDE.md").is_file()


@pytest.mark.parametrize("backend", ["powershell", "spec"])
def test_existing_private_output_requires_clean_directory_without_deletion(tmp_path: Path, backend: str) -> None:
    source, output = tmp_path / "source", tmp_path / "output"
    release_documents(source)
    output.mkdir()
    private = output / "SCRIPT_STEPS.md"
    private.write_text("retain existing private data", encoding="utf-8")
    if backend == "powershell":
        result = run_build_helper("Copy-ReleaseDocumentation",
            "Copy-ReleaseDocumentation -SourceRoot $env:REGEXPAD_TEST_SOURCE -DestinationRoot $env:REGEXPAD_TEST_OUTPUT",
            SOURCE=source, OUTPUT=output)
        assert result.returncode != 0
    else:
        function = cast(Callable[[Path, Path], None], spec_documentation_namespace()["_copy_release_documentation"])
        with pytest.raises(RuntimeError, match="Private development"):
            function(source, output)
    assert list(output.iterdir()) == [private]
    assert private.read_text(encoding="utf-8") == "retain existing private data"
