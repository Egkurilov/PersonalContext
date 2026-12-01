"""Session trust guard tests use synthetic native buffers, never a real desktop."""

import ctypes
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import personalcontext.windows.session_guard.session as session_guard
from personalcontext.windows.session_guard.structures import (
    SessionInfo,
    session_is_unlocked,
)


class FakeFunction:
    def __init__(self, callback):
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


class FakeLibraries:
    def __init__(self):
        self.info = SessionInfo()
        self.info.level = 1
        self.info.data.session_id = 123
        self.info.data.state = 0
        self.info.data.flags = 1
        self.freed = 0
        self.query_ok = True
        self.id_ok = True
        self.size = ctypes.sizeof(SessionInfo)
        self.kernel = type("Kernel", (), {})()
        self.wts = type("Wts", (), {})()
        self.kernel.GetCurrentProcessId = FakeFunction(lambda: 42)
        self.kernel.ProcessIdToSessionId = FakeFunction(self.get_session)
        self.wts.WTSQuerySessionInformationW = FakeFunction(self.query)
        self.wts.WTSFreeMemory = FakeFunction(self.free)

    def get_session(self, _process, output):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_uint32))[0] = 123
        return self.id_ok

    def query(self, _server, _session, _kind, output, size):
        ctypes.cast(output, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(self.info)
        ctypes.cast(size, ctypes.POINTER(ctypes.c_uint32))[0] = self.size
        return self.query_ok

    def free(self, _buffer):
        self.freed += 1


class SessionGuardTests(unittest.TestCase):
    def test_native_layout_and_only_active_unlocked_matching_session(self):
        info = SessionInfo()
        self.assertEqual((SessionInfo.data.offset, ctypes.sizeof(SessionInfo)), (8, 232))
        info.level, info.data.session_id, info.data.state, info.data.flags = 1, 123, 0, 1
        address, size = ctypes.addressof(info), ctypes.sizeof(info)
        self.assertTrue(session_is_unlocked(address, size, 123))
        self.assertFalse(session_is_unlocked(address, size - 1, 123))
        self.assertFalse(session_is_unlocked(address, size, 124))
        self.assertFalse(session_is_unlocked(address, size, 0))
        self.assertFalse(session_is_unlocked(address, size, 2**32 - 1))
        for field, value in (("state", 4), ("flags", 0), ("flags", -1)):
            with self.subTest(field=field, value=value):
                info.data.state, info.data.flags = 0, 1
                setattr(info.data, field, value)
                self.assertFalse(session_is_unlocked(address, size, 123))
        info.level = 2
        self.assertFalse(session_is_unlocked(address, size, 123))
        self.assertFalse(session_is_unlocked(0, size, 123))

    def test_native_wrapper_frees_buffer_on_success_and_failure(self):
        for query_ok, id_ok, size, expected in ((True, True, 232, True), (False, True, 232, False),
                                                (True, True, 1, False)):
            libraries = FakeLibraries()
            libraries.query_ok, libraries.id_ok, libraries.size = query_ok, id_ok, size
            with patch("personalcontext.windows.session_guard.session._supported_system", return_value=True), \
                 patch("personalcontext.windows.session_guard.session._libraries", return_value=(libraries.kernel, libraries.wts)):
                self.assertEqual(session_guard.current_session_unlocked(), expected)
            self.assertEqual(libraries.freed, 1)
        libraries = FakeLibraries()
        libraries.id_ok = False
        with patch("personalcontext.windows.session_guard.session._supported_system", return_value=True), \
             patch("personalcontext.windows.session_guard.session._libraries", return_value=(libraries.kernel, libraries.wts)):
            self.assertFalse(session_guard.current_session_unlocked())
        self.assertEqual(libraries.freed, 0)

    def test_buffer_is_freed_if_native_query_raises_after_allocating(self):
        libraries = FakeLibraries()
        def failing_query(*args):
            libraries.query(*args)
            raise OSError("synthetic")
        libraries.wts.WTSQuerySessionInformationW = FakeFunction(failing_query)
        with patch("personalcontext.windows.session_guard.session._supported_system", return_value=True), \
             patch("personalcontext.windows.session_guard.session._libraries", return_value=(libraries.kernel, libraries.wts)):
            self.assertFalse(session_guard.current_session_unlocked())
        self.assertEqual(libraries.freed, 1)

    def test_unsupported_system_and_library_failure_deny(self):
        with patch("personalcontext.windows.session_guard.session._supported_system", return_value=False), \
             patch("personalcontext.windows.session_guard.session._libraries") as libraries:
            self.assertFalse(session_guard.current_session_unlocked())
            libraries.assert_not_called()
        with patch("personalcontext.windows.session_guard.session._supported_system", return_value=True), \
             patch("personalcontext.windows.session_guard.session._libraries", side_effect=OSError):
            self.assertFalse(session_guard.current_session_unlocked())

    def test_only_supported_windows_builds_use_the_lock_flag(self):
        for platform, major, build, expected in (("win32", 6, 7601, False), ("win32", 10, 19045, False),
                                                 ("win32", 10, 22000, True), ("linux", 10, 22000, False)):
            fake = SimpleNamespace(platform=platform, getwindowsversion=lambda major=major, build=build: SimpleNamespace(major=major, build=build))
            with patch("personalcontext.windows.session_guard.session.sys", fake):
                self.assertEqual(session_guard._supported_system(), expected)
