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
    target_present = isinstance(target, str) and bool(target)
    arguments_match = shortcut.Arguments == arguments
    target_matches = bool(target_present and same_target(target, expected))
    if not arguments_match or not target_matches:
        raise RuntimeError(f"Startup shortcut invalid: target_present={target_present}, "
                           f"arguments_match={arguments_match}, target_matches={target_matches}, "
                           f"target_exists={bool(target_present and os.path.isfile(target))}, "
                           f"expected_exists={expected.is_file()}")


def same_target(target: str, expected: Path) -> bool:
    actual, wanted = os.path.abspath(target), os.path.abspath(expected)
    if os.path.normcase(actual) == os.path.normcase(wanted):
        return True
    if not os.path.isfile(actual) or not os.path.isfile(wanted):
        return False
    import pywintypes
    import win32api

    try:
        return os.path.normcase(win32api.GetShortPathName(actual)) == os.path.normcase(win32api.GetShortPathName(wanted))
    except (OSError, pywintypes.error):
        return False


def set_shortcut_arguments(path: Path, expected: Path, *, old: str, new: str) -> None:
    verify_shortcut(path, expected, arguments=old)
    from win32com.client import Dispatch

    shortcut = Dispatch("WScript.Shell").CreateShortcut(str(path))
    shortcut.Arguments = new
    shortcut.Save()
