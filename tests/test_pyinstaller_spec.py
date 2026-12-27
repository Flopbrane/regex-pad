"""PyInstallerのspecファイルを検証する。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from preview import package_runtime, wordpress_runtime


def test_pyinstaller_spec_collects_project_json_files() -> None:
    """PyInstallerのspecファイルのを集めるのプロジェクトのJSONのファイルを確認する。"""
    spec_text = Path("regex-pad.spec").read_text(encoding="utf-8")

    assert "def _project_json_datas():" in spec_text
    assert 'PROJECT_ROOT.rglob("*.json")' in spec_text
    assert "*_project_json_datas()," in spec_text
    assert "hiddenimports=APP_HIDDEN_IMPORTS" in spec_text
    assert '"app_logging.app_logger"' in spec_text
    assert '"macro.json_bridge"' in spec_text
    assert '"macro.json_data_model"' in spec_text
    assert '"macro.json_loader"' in spec_text
    assert '"macro.json_saver"' in spec_text
    assert '"macro.macro_normalizer"' in spec_text
    assert '"macro.macro_validator"' in spec_text
    assert '"macro.validation_types"' in spec_text
    assert '"build"' in spec_text
    assert '"dist"' in spec_text
    assert '"_internal"' in spec_text


def test_pyinstaller_spec_json_datas_include_current_project_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """PyInstallerのspecファイルのJSONの同梱データの含むの現在のプロジェクトのJSONを確認する。"""
    monkeypatch.setenv("REGEXPAD_SKIP_WORDPRESS_RUNTIME", "1")
    spec_path = Path("regex-pad.spec")
    spec_prefix = spec_path.read_text(encoding="utf-8").split("a = Analysis", maxsplit=1)[0]
    namespace: dict[str, object] = {"SPECPATH": str(spec_path.resolve().parent)}
    exec(spec_prefix, namespace)  # noqa: S102 - The project-owned spec prefix is evaluated for packaging coverage.

    app_datas = namespace["app_datas"]
    assert isinstance(app_datas, list)
    assert ("resources/app_text_ja.json", "resources") in app_datas
    assert ("resources/color_presets.json", "resources") in app_datas
    assert ("dictionaries/standards/standard_css.json", "dictionaries/standards") in app_datas
    assert (
        "dictionaries/standards/wordpress_class_tag_reference.json",
        "dictionaries/standards",
    ) in app_datas
    assert (
        "dictionaries/standards/wordpress_block_serialization_reference.json",
        "dictionaries/standards",
    ) in app_datas
    assert ("dictionaries/html_dict.json", "dictionaries") in app_datas
    assert ("dictionaries/wordpress_html_dict.json", "dictionaries") in app_datas
    assert ("macro/macro_format_v1.json", "macro") in app_datas
    assert ("linter_modification_manifest.json", ".") in app_datas
    assert ("config.json", ".") not in app_datas
    assert ("color_presets.json", ".") not in app_datas
    assert ("shortcutkey_ref.json", ".") not in app_datas
    assert all(not source.startswith("_internal/") for source, _target in app_datas)
    assert all(not source.startswith("runtime/") for source, _target in app_datas)
    assert all(not source.startswith("user_dictionaries/") for source, _target in app_datas)
    assert all("preset_json_files/" not in source for source, _target in app_datas)

    marker_path = tmp_path / "resources" / "private.md.marker.json"
    marker_path.parent.mkdir(parents=True)
    marker_path.write_text("{}", encoding="utf-8")
    namespace["PROJECT_ROOT"] = tmp_path
    project_json = cast(Callable[[], list[tuple[str, str]]], namespace["_project_json_datas"])
    directory_data = cast(Callable[[Path], list[tuple[str, str]]], namespace["_filtered_directory_datas"])
    assert not project_json()
    assert not directory_data(marker_path.parent)

    analysis_path = tmp_path / "analysis_cases" / "evidence_verification.json"
    analysis_path.parent.mkdir()
    analysis_path.write_text("{}", encoding="utf-8")
    namespace["PROJECT_ROOT"] = tmp_path
    project_json_datas = cast(
        Callable[[], list[tuple[str, str]]],
        namespace["_project_json_datas"],
    )
    assert (
        "analysis_cases/evidence_verification.json",
        "analysis_cases",
    ) in project_json_datas()
    for relative_path in (
        "shortcutkey_ref.json",
        "user_dictionaries/html_dict.json",
        "macro/preset_json_files/personal.json",
    ):
        sample = tmp_path / relative_path
        sample.parent.mkdir(parents=True, exist_ok=True)
        sample.write_text("{}", encoding="utf-8")
    assert all(
        source not in {
            "shortcutkey_ref.json",
            "user_dictionaries/html_dict.json",
            "macro/preset_json_files/personal.json",
        }
        for source, _target in project_json_datas()
    )


def test_pyinstaller_spec_builds_gui_app_without_upx() -> None:
    """UPXを省いた場合、PyInstallerのspecファイルがGUIのアプリを組み立てることを確認する。"""
    spec_text = Path("regex-pad.spec").read_text(encoding="utf-8")

    assert "console=False" in spec_text
    assert "upx=False" in spec_text


def test_build_script_isolates_host_dlls_and_checks_bundled_qt() -> None:
    """ビルドスクリプトがホスト側のDLLを分離し、同梱するQtを検査することを確認する。"""
    build_script = Path("build.ps1").read_text(encoding="utf-8")
    spec_text = Path("regex-pad.spec").read_text(encoding="utf-8")

    assert "--clean" in build_script
    assert "codex-runtimes" in build_script
    assert "OpenAI\\.CodexPrimaryRuntime" in build_script
    assert "Test-FrozenQtImports -AppDirectory $DistAppPath" in build_script
    assert 'QtCore.pyd' in build_script
    assert 'QtGui.pyd' in build_script
    assert 'QtWidgets.pyd' in build_script
    assert 'qwindows.dll' in build_script
    assert '_is_codex_runtime_path(binary[1])' in spec_text


def test_direct_spec_build_excludes_the_same_host_dll_paths_as_build_script(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """直接のspecファイルのビルドが同じホストのDLLのパスのとしてのビルドスクリプトを除外することを確認する。"""
    monkeypatch.setenv("REGEXPAD_SKIP_WORDPRESS_RUNTIME", "1")
    spec_prefix = Path("regex-pad.spec").read_text(encoding="utf-8").split(
        "a = Analysis", maxsplit=1
    )[0]
    namespace: dict[str, object] = {"SPECPATH": str(Path.cwd())}
    exec(spec_prefix, namespace)  # noqa: S102 - Evaluate the project-owned spec guard.
    is_host_path = cast(Callable[[str], bool], namespace["_is_codex_runtime_path"])
    assert is_host_path(r"C:\Users\test\.cache\codex-runtimes\bin")
    assert is_host_path(r"C:\Users\test\.codex\tmp\tools")
    assert is_host_path(r"C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.1")
    assert not is_host_path(r"D:\Dev\venvs\venv_txt_edit312\Scripts")


def test_build_script_copies_and_verifies_runtime_json_and_portable_settings() -> None:
    """ビルドスクリプトがコピーするとともに、実行環境のJSONとポータブルの設定を検証することを確認する。"""
    build_script = Path("build.ps1").read_text(encoding="utf-8")

    assert '$DictionarySourcePath = Join-Path $ProjectRoot "dictionaries"' in build_script
    assert "Assert-JsonFilesCopied" in build_script
    assert "Assert-ProjectJsonFilesBundled" in build_script
    assert '-SourceRoot $ProjectRoot' in build_script
    assert '-DestinationRoot $InternalPath' in build_script
    assert '-DestinationPath (Join-Path $InternalPath "dictionaries")' in build_script
    assert '$PortableFiles = @("color_presets.json", "shortcutkey_ref.json")' in build_script
    assert '"user_dictionaries", "macro\\preset_json_files"' in build_script
    assert "$PreservedPortableDataPath" in build_script
    assert 'Copy-PortableEntry -SourcePath $SourcePath' in build_script
    assert '-m settings.release_defaults --write' in build_script
    assert '-m settings.release_defaults --verify' in build_script
    assert '$ConfigSourcePath' not in build_script
    assert '"user_dictionaries"' in build_script
    assert '$LogOutputPath = Join-Path $DistAppPath "logs"' in build_script
    assert 'Test-Path -LiteralPath $LogOutputPath -PathType Container' in build_script


def _prepared_runtime(root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """パッケージ検証に使うWordPress実行環境の素材を用意する。"""
    import json

    for name in (
        *package_runtime.RUNTIME_FILES, "node/node-test/node.exe", "node/node-test/LICENSE",
        "node_modules/@wp-playground/wordpress/index.js", "node_modules/@php-wasm/node-8-3/index.js",
        "node_modules/@php-wasm/node-8-3/php.wasm", "node_modules/@php-wasm/node-8-3/LICENSE",
        "npm-cache/unused", "setup.log", "node/node-test/node_modules/npm/index.js", "node/node-test.zip",
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture", encoding="utf-8")
    (root / "ready.json").write_text(json.dumps({"playground": wordpress_runtime.PLAYGROUND_VERSION}))
    node = root / "node/node-test/node.exe"
    monkeypatch.setattr(package_runtime, "find_node", lambda root, **kwargs: node)
    return node


@pytest.mark.parametrize("override_root", [False, True])
def test_spec_bundles_runtime_dependencies_but_not_setup_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override_root: bool,
) -> None:
    """specファイルのを同梱するの実行環境の依存関係の一方のしないの準備のキャッシュを確認する。"""
    root = tmp_path / ("isolated-runtime" if override_root else "runtime/wordpress-preview")
    _prepared_runtime(root, monkeypatch)
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "DELET_ITEMS_LIST.md").write_text("inventory template")
    monkeypatch.delenv("REGEXPAD_SKIP_WORDPRESS_RUNTIME", raising=False)
    monkeypatch.delenv("REGEXPAD_WORDPRESS_RUNTIME_ROOT", raising=False)
    if override_root:
        monkeypatch.setenv("REGEXPAD_WORDPRESS_RUNTIME_ROOT", str(root))
    prefix = Path("regex-pad.spec").read_text(encoding="utf-8").split("a = Analysis", maxsplit=1)[0]
    namespace: dict[str, object] = {"SPECPATH": str(tmp_path)}
    exec(prefix, namespace)  # noqa: S102 - Evaluate the project-owned spec data selection.
    datas = namespace["DATAS"]
    assert isinstance(datas, list)
    collected = {
        (Path(destination) / Path(source).name).as_posix() for source, destination in datas
    }
    base = "runtime/wordpress-preview/"
    assert base + "wordpress.zip" in collected
    assert base + "sqlite.zip" in collected
    assert base + "node/node-test/node.exe" in collected
    assert base + "node/node-test/LICENSE" in collected
    assert base + "node_modules/@php-wasm/node-8-3/php.wasm" in collected
    assert base + "node_modules/@php-wasm/node-8-3/LICENSE" in collected
    assert not any("npm-cache" in name or "setup.log" in name or "node-test.zip" in name for name in collected)
    assert not any("node-test/node_modules/npm" in name for name in collected)


def test_runtime_bundle_fails_when_required_files_are_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """必要なファイルが不足すると、実行環境の同梱処理が失敗することを確認する。"""
    _prepared_runtime(tmp_path, monkeypatch)
    (tmp_path / "wordpress.zip").unlink()
    with pytest.raises(RuntimeError, match="not ready"):
        package_runtime.runtime_datas(tmp_path)


def test_runtime_bundle_requires_its_own_node(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """配布用の実行環境のを必要とするのその固有のNodeを確認する。"""
    _prepared_runtime(tmp_path, monkeypatch)
    monkeypatch.setattr(package_runtime, "find_node", lambda root, **kwargs: None)
    with pytest.raises(RuntimeError, match="portable Node"):
        package_runtime.runtime_datas(tmp_path)


def test_bundle_preparation_does_not_rely_on_build_machine_node(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """配布物の準備の行わないの依存するでのビルドのマシンのNodeを確認する。"""
    node = _prepared_runtime(tmp_path, monkeypatch)
    calls = []
    monkeypatch.setattr(package_runtime, "prepare_runtime", lambda *args: calls.append("runtime"))
    monkeypatch.setattr(package_runtime, "find_node", lambda *args, **kwargs: node if "node" in calls else None)
    monkeypatch.setattr(package_runtime, "_portable_node", lambda *args: calls.append("node") or node)
    package_runtime.prepare_bundle(tmp_path)
    assert calls == ["runtime", "node"]


def test_exe_prefers_complete_bundled_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """EXEのを優先するの完全な同梱の実行環境を確認する。"""
    bundled = tmp_path / "_internal"
    root = bundled / "runtime/wordpress-preview"
    _prepared_runtime(root, monkeypatch)
    monkeypatch.setattr(wordpress_runtime, "app_base_dir", lambda: tmp_path)
    monkeypatch.setattr(wordpress_runtime, "bundled_base_dir", lambda: bundled)
    assert wordpress_runtime.default_runtime_root() == root
    (root / "ready.json").unlink()
    assert wordpress_runtime.default_runtime_root() == tmp_path / "runtime/wordpress-preview"


@pytest.mark.parametrize("private_output", [False, True])
def test_direct_spec_places_actual_documents_beside_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private_output: bool,
) -> None:
    """Exercise spec wiring while replacing all PyInstaller builders with stubs."""
    monkeypatch.setenv("REGEXPAD_SKIP_WORDPRESS_RUNTIME", "1")
    root = Path.cwd()
    output = tmp_path / "distribution"
    from PyInstaller.config import CONF

    monkeypatch.setitem(CONF, "distpath", str(tmp_path))
    private = tmp_path / "regex-pad/SCRIPT_STEPS.md"
    if private_output:
        private.parent.mkdir()
        private.write_bytes(b"retain private record")
    collected: list[bool] = []

    def collect(*_args: object, **_kwargs: object) -> SimpleNamespace:
        collected.append(True)
        return SimpleNamespace(name=str(output))

    def analysis(*_args: object, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(binaries=[], pure=[], scripts=[], datas=kwargs["datas"])

    namespace: dict[str, object] = {
        "SPECPATH": str(root), "Analysis": analysis, "PYZ": lambda *_args: None,
        "EXE": lambda *_args, **_kwargs: None,
        "COLLECT": collect,
    }
    if private_output:
        with pytest.raises(RuntimeError, match="Private development records"):
            exec((root / "regex-pad.spec").read_text(encoding="utf-8"), namespace)  # noqa: S102
        assert not collected and not output.exists()
        assert private.read_bytes() == b"retain private record"
        return
    exec((root / "regex-pad.spec").read_text(encoding="utf-8"), namespace)  # noqa: S102 - No real builder runs.
    for name in ("readme.txt", "readme_jp.txt", "howtouse.txt", "howtouse_jp.txt", "LICENSE", "LICENSE.txt",
                 "SOURCE_CODE.md", "README.md", "README_jp.md", "docs/HOW_TO_USE.md", "docs_jp/HOW_TO_USE_jp.md"):
        assert (output / name).read_bytes() == (root / name).read_bytes()
    assert (output / "LICENSES/qt-for-python/LGPL-3.0-only.txt").is_file()
    assert (output / "docs/PREVIEW_GUIDE.md").is_file()
    for name in ("SCRIPT_STEPS.md", "docs/SECURITY_CHECKS.md", "docs/SECURITY.md", "脆弱性対策.md"):
        assert not (output / name).exists()
    datas = cast(list[tuple[str, str]], namespace["DATAS"])
    bundled = {(Path(destination) / Path(source).name).as_posix() for source, destination in datas}
    for name in ("resources/help/index.html", "resources/help/css/help_style.css", "resources/help/js/help_tools.js",
                 "resources/wordpress_preview/bridge.mjs", "resources/wordpress_preview/boot-cache.mjs",
                 "resources/wordpress_preview/theme.mjs", "resources/wordpress_preview/display-security.mjs",
                 "resources/wordpress_preview/display-security.php", "resources/wordpress_preview/security-policy.json",
                 "dictionaries/marker_style_schema.json"):
        assert name in bundled
