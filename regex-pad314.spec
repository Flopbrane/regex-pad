# Python 3.14 entry point; keep resource and privacy rules in the shared spec.
import sys
from pathlib import Path

from PyInstaller.config import CONF

if sys.version_info[:2] != (3, 14):
    raise RuntimeError("regex-pad314.spec requires Python 3.14")

project_root = Path(SPECPATH).resolve()  # noqa: F821 - supplied by PyInstaller
dist_root = Path(CONF["distpath"]).resolve()
if dist_root == (project_root / "dist").resolve():
    raise RuntimeError("Use build314.ps1 or a separate --distpath such as dist/py314")

shared_spec = project_root / "regex-pad.spec"
exec(compile(shared_spec.read_text(encoding="utf-8"), str(shared_spec), "exec"), globals())  # noqa: S102
