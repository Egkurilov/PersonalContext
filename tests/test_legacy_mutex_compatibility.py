"""Synthetic old and new processes share a same-session exclusion boundary."""

import hashlib
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch


def old_name(path):
    digest = hashlib.sha256(str(path.resolve()).casefold().encode()).hexdigest()
    return "Local\\PersonalContext-" + digest


@unittest.skipUnless(sys.platform == "win32", "Windows named objects required")
class LegacyMutexCompatibilityTests(unittest.TestCase):
    def test_old_instance_blocks_new_before_database_or_socket(self):
        import win32event

        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / "PersonalContext" / "data"
            data.mkdir(parents=True)
            mutex = win32event.CreateMutex(None, False, old_name(data))
            code = """
from unittest.mock import patch
from personalcontext.__main__ import main
with patch('webbrowser.open'), patch('socket.socket', side_effect=AssertionError('unexpected socket')):
    assert main() == 0
"""
            environment = os.environ.copy()
            environment["LOCALAPPDATA"] = directory
            try:
                subprocess.run([sys.executable, "-c", code], env=environment, check=True, capture_output=True, timeout=15)
                self.assertFalse((data / "context.db").exists())
            finally:
                mutex.Close()

    def test_new_instance_blocks_old_name(self):
        import win32api
        import win32event
        import winerror

        from personalcontext.windows.instance_lock import acquire_instance

        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            lock = acquire_instance(data)
            self.assertIsNotNone(lock)
            try:
                other = win32event.CreateMutex(None, False, old_name(data))
                try:
                    self.assertEqual(win32api.GetLastError(), winerror.ERROR_ALREADY_EXISTS)
                finally:
                    other.Close()
            finally:
                assert lock is not None
                lock.close()

    def test_shutdown_falls_back_to_old_event(self):
        import win32event

        from personalcontext.windows.lifecycle import request_shutdown

        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            name = old_name(data)
            mutex = win32event.CreateMutex(None, False, name)
            event = win32event.CreateEvent(None, True, False, name + "-stop")
            seen = []

            def old_instance():
                seen.append(win32event.WaitForSingleObject(event, 2000))
                mutex.Close()

            worker = threading.Thread(target=old_instance)
            worker.start()
            try:
                self.assertEqual(request_shutdown(data), 0)
            finally:
                worker.join(3)
                event.Close()
            self.assertFalse(worker.is_alive())
            self.assertEqual(seen, [win32event.WAIT_OBJECT_0])

    def test_partial_acquisition_failure_releases_legacy_mutex(self):
        import pywintypes
        import win32event

        from personalcontext.windows.instance_lock import acquire_instance

        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            create = win32event.CreateMutex

            def failing(attributes, owner, name):
                if name.startswith("Global\\"):
                    raise OSError("synthetic")
                return create(attributes, owner, name)

            with (patch("personalcontext.windows.instance_lock.win32event.CreateMutex", side_effect=failing),
                  self.assertRaises(OSError)):
                acquire_instance(data)
            with self.assertRaises(pywintypes.error):
                win32event.OpenMutex(win32event.SYNCHRONIZE, False, old_name(data))
