"""Synthetic Win32 responses; no actual desktop or activity is inspected."""

import ctypes
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_windows_session_guard import FakeFunction

from personalcontext.app import create_app
from personalcontext.windows.session_guard import desktop


class FakeUser32:
    def __init__(self):
        self.name = "Default"
        self.open_ok = self.query_ok = self.close_ok = True
        self.active = self.active_ok = True
        self.active_size = ctypes.sizeof(ctypes.c_int32)
        self.reported_size = None
        self.open_args = None
        self.closed = []
        self.OpenInputDesktop = FakeFunction(self.open)
        self.GetUserObjectInformationW = FakeFunction(self.query)
        self.CloseDesktop = FakeFunction(self.close)

    def open(self, *args):
        self.open_args = args
        return 42 if self.open_ok else 0

    def query(self, handle, index, buffer, length, needed):
        assert handle == 42
        if index == 6:
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_int32))[0] = self.active
            ctypes.cast(needed, ctypes.POINTER(ctypes.c_uint32))[0] = self.active_size
            return self.active_ok
        assert index == 2
        buffer.value = self.name
        ctypes.cast(needed, ctypes.POINTER(ctypes.c_uint32))[0] = (
            self.reported_size if self.reported_size is not None else (len(self.name) + 1) * ctypes.sizeof(ctypes.c_wchar))
        assert length == ctypes.sizeof(buffer)
        return self.query_ok

    def close(self, handle):
        self.closed.append(handle)
        return self.close_ok


class InputDesktopTests(unittest.TestCase):
    def run_guard(self, user):
        with patch.object(desktop, "_supported_system", return_value=True), patch.object(desktop, "_user32", return_value=user):
            return desktop.input_desktop_is_default()

    def test_only_exact_default_desktop_is_accepted(self):
        for name, expected in (("Default", True), ("Winlogon", False), ("ScreenSaver", False),
                               ("default", False), ("", False), ("DefaultX", False)):
            with self.subTest(name=name):
                user = FakeUser32()
                user.name = name
                self.assertEqual(self.run_guard(user), expected)
                self.assertEqual(user.open_args, (0, False, 1))
                self.assertEqual(user.closed, [42])

    def test_failures_and_invalid_lengths_deny_and_close(self):
        for field, value in (("open_ok", False), ("query_ok", False), ("close_ok", False),
                             ("active", False), ("active", -1), ("active_ok", False),
                             ("active_size", 0), ("active_size", 8),
                             ("reported_size", 0), ("reported_size", 1), ("reported_size", 4096)):
            with self.subTest(field=field, value=value):
                user = FakeUser32()
                setattr(user, field, value)
                self.assertFalse(self.run_guard(user))
                self.assertEqual(user.closed, [] if field == "open_ok" else [42])

    def test_exception_closes_handle_and_unsupported_system_denies(self):
        user = FakeUser32()
        user.GetUserObjectInformationW = FakeFunction(lambda *_: (_ for _ in ()).throw(OSError("synthetic")))
        self.assertFalse(self.run_guard(user))
        self.assertEqual(user.closed, [42])
        user = FakeUser32()
        user.CloseDesktop = FakeFunction(lambda *_: (_ for _ in ()).throw(OSError("synthetic")))
        self.assertFalse(self.run_guard(user))
        with patch.object(desktop, "_supported_system", return_value=False), patch.object(desktop, "_user32") as library:
            self.assertFalse(desktop.input_desktop_is_default())
            library.assert_not_called()
        with patch.object(desktop, "_supported_system", return_value=True), patch.object(desktop, "_user32", side_effect=OSError):
            self.assertFalse(desktop.input_desktop_is_default())

    def test_application_exposes_but_never_invokes_guard_on_startup(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch("personalcontext.app.input_desktop_is_default") as guard:
            app = create_app(Path(directory) / "synthetic.db")
            with TestClient(app):
                self.assertIs(app.state.windows_desktop_guard, guard)
                guard.assert_not_called()
