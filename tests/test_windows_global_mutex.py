"""Instance names must span sessions while remaining user and path scoped."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows named mutex required")
class GlobalMutexNameTests(unittest.TestCase):
    def test_namespace_user_scope_and_path_scope(self):
        from personalcontext.windows.lifecycle import mutex_name

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile"
            with patch("personalcontext.windows.lifecycle._current_user_sid", return_value="synthetic-user-one"):
                first = mutex_name(path)
                self.assertEqual(first, mutex_name(path))
                self.assertNotEqual(first, mutex_name(path / "different"))
            with patch("personalcontext.windows.lifecycle._current_user_sid", return_value="synthetic-user-two"):
                second = mutex_name(path)
            self.assertTrue(first.startswith("Global\\PersonalContext-"))
            self.assertNotEqual(first, second)
            self.assertNotIn("synthetic-user", first)

    def test_global_mutex_and_shutdown_event_are_openable(self):
        import win32api
        import win32event

        from personalcontext.windows.lifecycle import mutex_name, request_shutdown

        with tempfile.TemporaryDirectory() as directory:
            name = mutex_name(Path(directory))
            self.assertTrue(name.startswith("Global\\"))
            mutex = win32event.CreateMutex(None, False, name)
            event = win32event.CreateEvent(None, True, False, name + "-stop")
            try:
                self.assertNotEqual(win32event.WaitForSingleObject(event, 0), win32event.WAIT_OBJECT_0)
                win32event.SetEvent(event)
                self.assertEqual(win32event.WaitForSingleObject(event, 0), win32event.WAIT_OBJECT_0)
            finally:
                win32api.CloseHandle(event)
                win32api.CloseHandle(mutex)
            self.assertEqual(request_shutdown(Path(directory)), 0)

    def test_user_identity_failure_does_not_fall_back_to_session_lock(self):
        from personalcontext.windows.lifecycle import mutex_name

        with (tempfile.TemporaryDirectory() as directory,
              patch("personalcontext.windows.lifecycle._current_user_sid", side_effect=OSError("synthetic")),
              self.assertRaises(OSError)):
            mutex_name(Path(directory))

    def test_existing_global_mutex_releases_transient_legacy_mutex(self):
        import pywintypes
        import win32event

        from personalcontext.windows.instance_lock import acquire_instance
        from personalcontext.windows.lifecycle import legacy_mutex_name, mutex_name

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            current = win32event.CreateMutex(None, False, mutex_name(path))
            try:
                self.assertIsNone(acquire_instance(path))
                with self.assertRaises(pywintypes.error):
                    win32event.OpenMutex(win32event.SYNCHRONIZE, False, legacy_mutex_name(path))
            finally:
                current.Close()
