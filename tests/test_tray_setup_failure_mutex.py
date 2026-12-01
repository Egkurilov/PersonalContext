"""A tray setup failure cannot release the mutex while the server is alive."""

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows named mutex required")
class TraySetupFailureMutexTests(unittest.TestCase):
    def exercise(self, startup_failure):
        import win32api
        import win32event

        from personalcontext.__main__ import main
        from personalcontext.windows.lifecycle import mutex_name

        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        outcomes = []

        def server_run(**_kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("Synthetic server timed out")

        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "PersonalContext" / "data"
            with (patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                  patch("sys.argv", ["personalcontext"]),
                  patch("personalcontext.__main__.socket.socket"),
                  patch("personalcontext.__main__.create_app"),
                  patch("personalcontext.__main__.loopback_server_config"),
                  patch("personalcontext.__main__.uvicorn.Server") as server_factory,
                  patch("personalcontext.__main__.time") as clock,
                  patch("personalcontext.__main__.win32api.MessageBox"),
                  patch("personalcontext.__main__.OwnerSetupWindow", side_effect=RuntimeError("synthetic"))):
                clock.monotonic.side_effect = [0, 11]
                server_factory.return_value.started = not startup_failure
                server_factory.return_value.run.side_effect = server_run

                def run():
                    try:
                        outcomes.append(main())
                    except RuntimeError as error:
                        outcomes.append(str(error))
                    finally:
                        finished.set()

                worker = threading.Thread(target=run)
                worker.start()
                try:
                    self.assertTrue(entered.wait(3))
                    self.assertFalse(finished.wait(0.5))
                    mutex = win32event.OpenMutex(win32event.SYNCHRONIZE, False, mutex_name(data_dir))
                    win32api.CloseHandle(mutex)
                finally:
                    release.set()
                    worker.join(5)
                self.assertFalse(worker.is_alive())
                self.assertEqual(outcomes, [1] if startup_failure else ["synthetic"])

    def test_setup_exception_waits_for_server_before_releasing_mutex(self):
        self.exercise(False)

    def test_failed_startup_waits_for_server_before_releasing_mutex(self):
        self.exercise(True)
