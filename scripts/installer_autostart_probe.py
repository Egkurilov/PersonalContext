"""Read a shortcut created by the isolated installer smoke test."""

import os
from pathlib import Path


def startup_shortcut() -> Path:
    from win32com.shell import shell, shellcon

    folder = shell.SHGetFolderPath(0, shellcon.CSIDL_STARTUP, 0, 0)
    return Path(folder) / "PersonalContext.lnk"


def verify_shortcut(path: Path, expected: Path, *, arguments: str = "") -> None:
    if not path.is_file() or path.is_symlink():
        raise RuntimeError("Startup shortcut missing or invalid")
    from win32com.client import Dispatch

    shortcut = Dispatch("WScript.Shell").CreateShortcut(str(path))
    target = shortcut.TargetPath
    if (not isinstance(target, str) or not target or shortcut.Arguments != arguments
            or os.path.normcase(os.path.abspath(target)) != os.path.normcase(os.path.abspath(expected))):
        raise RuntimeError("Startup shortcut target or arguments invalid")


def set_shortcut_arguments(path: Path, expected: Path, *, old: str, new: str) -> None:
    verify_shortcut(path, expected, arguments=old)
    from win32com.client import Dispatch

    shortcut = Dispatch("WScript.Shell").CreateShortcut(str(path))
    shortcut.Arguments = new
    shortcut.Save()
