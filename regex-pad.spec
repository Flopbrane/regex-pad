# ruff: noqa: F821
import hashlib
import os
import shutil
import sys
from pathlib import Path

from PyInstaller.config import CONF

# ======================================================
# regex-pad PyInstaller spec
# ======================================================
# - EXE名は regex-pad.exe
# - module_cleaner.exe も同じフォルダに作成
# - dist側フォルダ名は regex-pad
# - resources / assets を _internal 配下へ同梱
# - exeアイコンに assets/icons/regex_pad_icon.ico を使用
# ======================================================

PROJECT_ROOT = Path(SPECPATH)
PROJECT_DIR = PROJECT_ROOT
sys.path.insert(0, str(PROJECT_DIR))


def _is_codex_runtime_path(path):
    """Ignore host DLL paths for both direct spec and build.ps1 builds."""
    normalized = str(path).replace("/", "\\").lower()
    return any(marker in normalized for marker in (
        "\\.cache\\codex-runtimes",
        "\\.codex\\tmp",
        "\\windowsapps\\openai.codexprimaryruntime.",
    ))


# A direct `pyinstaller regex-pad.spec` build needs the same isolation as build.ps1.
os.environ["PATH"] = os.pathsep.join(
    path for path in os.environ.get("PATH", "").split(os.pathsep)
    if not _is_codex_runtime_path(path)
)

from preview.package_runtime import runtime_datas

APP_NAME = "regex-pad"
DIST_FOLDER_NAME = "regex-pad"

# COLLECT puts runtime data under _internal. User-facing documents belong
# beside the EXE, including when the spec is used without build.ps1.
RELEASE_DOCUMENT_FILES = (
    "readme.txt", "readme_jp.txt", "howtouse.txt", "howtouse_jp.txt",
    "LICENSE", "LICENSE.txt", "SOURCE_CODE.md", "README.md", "README_jp.md",
    "THIRD_PARTY_NOTICES.md", "release_notes_draft.md",
)
RELEASE_DOCUMENT_FOLDERS = ("docs", "docs_jp", "LICENSES")
PRIVATE_RELEASE_DOCUMENT_NAMES = ("script_steps.md", "script_step.md", "security_checks.md", "security.md", "脆弱性対策.md")


def _is_private_release_document(path):
    name = path.name.casefold()
    return any(name == private or name.startswith(private + ".") for private in PRIVATE_RELEASE_DOCUMENT_NAMES)


def _copy_release_documentation(source_root, destination_root):
    """Copy complete documentation to the COLLECT output without running a build."""
    source_root, destination_root = Path(source_root), Path(destination_root)
    if destination_root.exists() and any(_is_private_release_document(path) for path in destination_root.rglob("*") if path.is_file()):
        raise RuntimeError("Private development records exist in output; choose a clean distribution directory")
    for name in RELEASE_DOCUMENT_FILES:
        if not (source_root / name).is_file():
            raise RuntimeError(f"Required release document was not found: {source_root / name}")
    for name in RELEASE_DOCUMENT_FOLDERS:
        if not (source_root / name).is_dir():
            raise RuntimeError(f"Required release documentation folder was not found: {source_root / name}")
    if not (source_root / "docs/PREVIEW_GUIDE.md").is_file():
        raise RuntimeError("Required release document was not found: docs/PREVIEW_GUIDE.md")
    paths = [source_root / name for name in RELEASE_DOCUMENT_FILES]
    for name in RELEASE_DOCUMENT_FOLDERS:
        paths.extend(path for path in (source_root / name).rglob("*") if path.is_file())
    for source in paths:
        if _is_private_release_document(source):
            continue
        destination = destination_root / source.relative_to(source_root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(destination.read_bytes()).digest():
            raise RuntimeError(f"Copied release document differs from source: {destination}")

# Keep the recording-only Logger core and the staged pseudo-macro modules in
# the executable even before every module has a direct runtime import path.
APP_HIDDEN_IMPORTS = [
    # QtNetwork is required by explicit asynchronous link checks. Its
    # PyInstaller hook also selects the matching Qt network dependencies.
    "PySide6.QtNetwork",
    "app_logging",
    "app_logging.app_logger",
    "app_logging.log_storage",
    "app_logging.log_types",
    "macro",
    "macro.json_bridge",
    "macro.json_data_model",
    "macro.json_loader",
    "macro.json_paths",
    "macro.json_saver",
    "macro.macro_linter",
    "macro.macro_model",
    "macro.macro_manager",
    "macro.macro_normalizer",
    "macro.macro_parser",
    "macro.macro_preview",
    "macro.macro_runner",
    "macro.macro_validator",
    "macro.validation_types",
    "macro.editor_data_model",
    "macro.editor_bridge",
    "macro.editor_session",
    "dialogs.macro_step_editor_widget",
    "dialogs.macro_diagnostic_table",
    "dialogs.macro_editor_window",
    "dialogs.macro_editor_controller",
    "dialogs.macro_editor_history",
    "dialogs.macro_step_tree",
    "dialogs.macro_execution_controller",
    "dialogs.macro_run_preview_dialog",
]

ICON_FILE = PROJECT_DIR / "assets" / "icons" / "regex_pad_icon.ico"
ICON_PATH = str(ICON_FILE) if ICON_FILE.exists() else None

def _is_marker_data_path(parts):
    """Do not package user marker data or marker installer backups."""
    return any(
        part.lower() == "marker"
        or part.lower().startswith("marker-install-backup-")
        or part.lower().endswith(".marker.json")
        for part in parts
    )


def _filtered_directory_datas(directory):
    """Collect resources without user marker folders or installer backups."""
    return [
        (str(path), path.parent.relative_to(PROJECT_ROOT).as_posix())
        for path in directory.rglob("*")
        if path.is_file() and not _is_marker_data_path(path.relative_to(PROJECT_ROOT).parts)
    ]


def _project_json_datas():
    # Keep Linter evidence JSON (including analysis_cases and root verification
    # records) in the bundle.  They are retained research material; only the
    # validated dictionaries under dictionaries/ are used as runtime rules.
    ignored_parts = {"build", "dist", "_internal", ".git", ".vscode", "runtime", "Temp", "install_records", "logs", "cache", "modules", "data", "user_dictionaries", "preset_json_files", ".deleted_presets", "tests", "test_sample", "sample", "autosave", ".depricated"}
    ignored_names = {"pyrightconfig.json"}
    user_editable_root_json = {Path("config.json"), Path("settings.json"), Path("color_presets.json"), Path("shortcutkey_ref.json")}
    datas = []
    for json_path in PROJECT_ROOT.rglob("*.json"):
        relative_path = json_path.relative_to(PROJECT_ROOT)
        if relative_path.name in ignored_names:
            continue
        if relative_path in user_editable_root_json:
            continue
        if _is_marker_data_path(relative_path.parts):
            continue
        if any(part in ignored_parts for part in relative_path.parts):
            continue
        if any(part.startswith("table-update-backup-") for part in relative_path.parts):
            continue
        datas.append(
            (
                relative_path.as_posix(),
                relative_path.parent.as_posix()
                if relative_path.parent != Path(".")
                else ".",
            )
        )
    return datas


app_datas = [
    *_project_json_datas(),
]

DATAS = [*app_datas]
deletion_list = PROJECT_DIR / "DELET_ITEMS_LIST.md"
if not deletion_list.is_file():
    raise RuntimeError("DELET_ITEMS_LIST.md is required for the packaged cleanup inventory.")
DATAS.append((str(deletion_list), "."))

# An onedir distribution carries all preview dependencies under _internal.
# Direct spec builds require prepared data; build.ps1 prepares it automatically.
if os.environ.get("REGEXPAD_SKIP_WORDPRESS_RUNTIME") != "1":
    runtime_root = Path(os.environ.get(
        "REGEXPAD_WORDPRESS_RUNTIME_ROOT", str(PROJECT_DIR / "runtime" / "wordpress-preview")
    ))
    DATAS.extend(runtime_datas(runtime_root))

resources_dir = PROJECT_DIR / "resources"
if resources_dir.exists():
    DATAS.extend(_filtered_directory_datas(resources_dir))

assets_dir = PROJECT_DIR / "assets"
if assets_dir.exists():
    DATAS.extend(_filtered_directory_datas(assets_dir))


a = Analysis(
    ["main.py"],
    pathex=[str(PROJECT_DIR)],
    binaries=[],
    datas=DATAS,
    hiddenimports=APP_HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
for binary in a.binaries:
    if _is_codex_runtime_path(binary[1]):
        raise RuntimeError(f"Host runtime DLL entered the application bundle: {binary[1]}")
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    version=os.environ.get("REGEXPAD_VERSION_RESOURCE") or None,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON_PATH,
)

cleaner_a = Analysis(
    ["module_cleaner.py"],
    pathex=[str(PROJECT_DIR)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
for binary in cleaner_a.binaries:
    if _is_codex_runtime_path(binary[1]):
        raise RuntimeError(f"Host runtime DLL entered the cleaner bundle: {binary[1]}")
cleaner_pyz = PYZ(cleaner_a.pure)

cleaner_exe = EXE(
    cleaner_pyz,
    cleaner_a.scripts,
    [],
    exclude_binaries=True,
    name="module_cleaner",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# COLLECT can remove an existing onedir. Refuse before it touches private files.
existing_output = Path(CONF["distpath"]) / DIST_FOLDER_NAME
if existing_output.exists() and any(_is_private_release_document(path) for path in existing_output.rglob("*") if path.is_file()):
    raise RuntimeError("Private development records exist in output; choose a clean distribution directory")

coll = COLLECT(
    exe,
    cleaner_exe,
    a.binaries,
    cleaner_a.binaries,
    a.datas,
    cleaner_a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='regex-pad',
)

_copy_release_documentation(PROJECT_DIR, Path(coll.name))
