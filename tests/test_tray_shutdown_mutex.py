"""A blocked synthetic server must retain the Windows single-instance mutex."""

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows named mutex required")
class TrayShutdownMutexTests(unittest.TestCase):
    def test_mutex_remains_until_server_thread_has_exited(self):
        import win32api
        import win32event

        from personalcontext.__main__ import main
        from personalcontext.windows.lifecycle import legacy_mutex_name, mutex_name

        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        result = []

        def server_run(**_kwargs):
            entered.set()
            if not release.wait(20):
                raise RuntimeError("Synthetic server timed out")

        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "PersonalContext" / "data"
            with (patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                  patch("sys.argv", ["personalcontext"]),
                  patch("personalcontext.__main__.socket.socket"),
                  patch("personalcontext.__main__.create_app"),
                  patch("personalcontext.__main__.loopback_server_config"),
                  patch("personalcontext.__main__.uvicorn.Server") as server_factory,
                  patch("personalcontext.__main__.pystray.Icon"),
                  patch("personalcontext.__main__.win32api.MessageBox")):
                server_factory.return_value.started = True
                server_factory.return_value.run.side_effect = server_run

                def run():
                    try:
                        result.append(main())
                    finally:
                        finished.set()

                worker = threading.Thread(target=run)
                worker.start()
                try:
                    self.assertTrue(entered.wait(3))
                    self.assertFalse(finished.wait(11), "Main released the mutex before server exit")
                    for name in (mutex_name(data_dir), legacy_mutex_name(data_dir)):
                        mutex = win32event.OpenMutex(win32event.SYNCHRONIZE, False, name)
                        win32api.CloseHandle(mutex)
                finally:
                    release.set()
                    worker.join(5)
                self.assertFalse(worker.is_alive())
                self.assertEqual(result, [0])
