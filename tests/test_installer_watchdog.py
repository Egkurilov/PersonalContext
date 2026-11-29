"""The CI smoke watchdog reports hangs and preserves diagnostic output."""

import contextlib
import io
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from scripts.installer_watchdog import run_bounded


class InstallerWatchdogTests(unittest.TestCase):
    def test_failed_tree_stop_does_not_wait_for_surviving_child(self):
        children = []

        def failed_stop(process):
            children.append(process)
            raise RuntimeError("synthetic stop failure")

        started = time.monotonic()
        try:
            with patch("scripts.installer_watchdog._stop_process", side_effect=failed_stop), \
                    self.assertRaisesRegex(RuntimeError, "synthetic stop failure"):
                run_bounded([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2)
            elapsed = time.monotonic() - started
        finally:
            for process in children:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
        self.assertLess(elapsed, 3)

    def test_success_and_failure_forward_output(self):
        for exit_code in (0, 7):
            with self.subTest(exit_code=exit_code):
                output = io.StringIO()
                code = f"import sys; print('synthetic stage', flush=True); sys.exit({exit_code})"
                with contextlib.redirect_stdout(output):
                    if exit_code:
                        with self.assertRaises(subprocess.CalledProcessError):
                            run_bounded([sys.executable, "-c", code], timeout=5)
                    else:
                        run_bounded([sys.executable, "-c", code], timeout=5)
                self.assertIn("synthetic stage", output.getvalue())

    def test_timeout_is_bounded_and_reports_last_stage(self):
        output = io.StringIO()
        code = "import time; print('synthetic stage', flush=True); time.sleep(20)"
        started = time.monotonic()
        with contextlib.redirect_stdout(output), self.assertRaises(subprocess.TimeoutExpired):
            run_bounded([sys.executable, "-c", code], timeout=1)
        self.assertIn("synthetic stage", output.getvalue())
        self.assertLess(time.monotonic() - started, 8)
