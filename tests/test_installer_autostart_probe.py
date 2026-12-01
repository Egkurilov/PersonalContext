"""Inspect synthetic Windows shortcuts without touching the Startup folder."""

import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == "win32", "Windows shortcut support required")
class InstallerAutostartProbeTests(unittest.TestCase):
    def test_shortcut_target_and_arguments_are_checked(self):
        from win32com.client import Dispatch

        from scripts.installer_autostart_probe import (
            set_shortcut_arguments,
            verify_shortcut,
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.lnk"
            expected = Path(directory) / "app" / "PersonalContext.exe"
            shortcut = Dispatch("WScript.Shell").CreateShortcut(str(path))
            shortcut.TargetPath = str(expected)
            shortcut.Save()
            verify_shortcut(path, expected)
            with self.assertRaises(RuntimeError):
                verify_shortcut(path, expected.parent / "other.exe")
            shortcut.Arguments = "--demo"
            shortcut.Save()
            with self.assertRaises(RuntimeError):
                verify_shortcut(path, expected)
            set_shortcut_arguments(path, expected, old="--demo", new="")
            verify_shortcut(path, expected)

    def test_missing_shortcut_is_rejected(self):
        from scripts.installer_autostart_probe import verify_shortcut

        with tempfile.TemporaryDirectory() as directory, self.assertRaises(RuntimeError):
            verify_shortcut(Path(directory) / "missing.lnk", Path(directory) / "app.exe")

    def test_existing_short_path_alias_matches_the_same_executable(self):
        import os

        import win32api
        from win32com.client import Dispatch

        from scripts.installer_autostart_probe import verify_shortcut

        with tempfile.TemporaryDirectory(prefix="pc synthetic long ") as directory:
            root = Path(directory)
            target, path = root / "PersonalContext.exe", root / "synthetic.lnk"
            target.touch()
            short = win32api.GetShortPathName(str(target))
            if os.path.normcase(short) == os.path.normcase(str(target)):
                self.skipTest("8.3 aliases unavailable for this temporary directory")
            shortcut = Dispatch("WScript.Shell").CreateShortcut(str(path))
            shortcut.TargetPath = str(target)
            shortcut.Save()
            verify_shortcut(path, Path(short))
