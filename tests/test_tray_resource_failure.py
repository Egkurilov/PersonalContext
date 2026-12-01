"""Startup failures must release the single-instance lock."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows named mutex required")
class TrayResourceFailureTests(unittest.TestCase):
    def test_event_and_socket_failures_release_instance(self):
        import pywintypes
        import win32event

        from personalcontext.__main__ import main
        from personalcontext.windows.instance_lock import acquire_instance
        from personalcontext.windows.lifecycle import mutex_name

        failures = (("win32event.CreateEvent", pywintypes.error(5, "CreateEvent", "synthetic")),
                    ("socket.socket", OSError("synthetic")))
        for target, failure in failures:
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                data_dir = Path(directory) / "PersonalContext" / "data"
                with (patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                      patch("sys.argv", ["personalcontext"]),
                      patch("personalcontext.__main__.win32api.MessageBox"),
                      patch("personalcontext.__main__." + target, side_effect=failure)):
                    self.assertEqual(main(), 1)
                lock = acquire_instance(data_dir)
                self.assertIsNotNone(lock)
                if lock is not None:
                    lock.close()
                with self.assertRaises(pywintypes.error):
                    win32event.OpenEvent(win32event.EVENT_MODIFY_STATE, False, mutex_name(data_dir) + "-stop")
