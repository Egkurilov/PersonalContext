"""A synthetic lease held by a killed app process recovers after expiry."""

import multiprocessing
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient
from support_app_crash_worker import lease_then_wait
from test_sources_http import ORIGIN

from personalcontext.app import create_app


class AppLifespanLeaseRecoveryTests(unittest.TestCase):
    def test_killed_process_lease_recovers_in_restarted_app(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "context.db"
            parent, child = multiprocessing.get_context("spawn").Pipe()
            process = multiprocessing.get_context("spawn").Process(target=lease_then_wait, args=(str(path), child))
            try:
                process.start()
                child.close()
                self.assertTrue(parent.poll(30), "Synthetic job was not leased")
                self.assertEqual(parent.recv(), "leased")
                with closing(sqlite3.connect(path)) as connection:
                    active_until = connection.execute(
                        "SELECT lease_until FROM jobs WHERE idempotency_key='synthetic-lease-job'",
                    ).fetchone()[0]
                self.assertGreater(active_until, time.time(), "Synthetic lease expired before process kill")
                process.kill()
                process.join(10)
                self.assertFalse(process.is_alive())
                self.assertNotEqual(process.exitcode, 0)
                with closing(sqlite3.connect(path)) as connection:
                    status, attempts, lease_until = connection.execute(
                        "SELECT status,attempts,lease_until FROM jobs WHERE idempotency_key='synthetic-lease-job'",
                    ).fetchone()
                self.assertEqual((status, attempts), ("running", 1))
                deadline = time.monotonic() + 10
                while time.time() <= lease_until and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertGreater(time.time(), lease_until)
                self._verify_recovery(path)
            finally:
                if process.pid is not None and process.is_alive():
                    process.kill()
                    process.join(10)
                parent.close()
                child.close()

    def _verify_recovery(self, path):
        app = create_app(path)
        handled = threading.Event()

        async def handler(_key):
            handled.set()

        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
            self.assertTrue(app.state.capture_latch.is_paused())

            async def register():
                app.state.scheduler.handlers["synthetic.lease"] = handler

            client.portal.call(register)
            self.assertTrue(handled.wait(10), "Synthetic job was not recovered")
            deadline = time.monotonic() + 5
            row = None
            while time.monotonic() < deadline:
                with closing(sqlite3.connect(path)) as connection:
                    row = connection.execute("SELECT status,attempts FROM jobs WHERE idempotency_key='synthetic-lease-job'").fetchone()
                if row == ("done", 2):
                    break
                time.sleep(0.05)
            self.assertEqual(row, ("done", 2))
