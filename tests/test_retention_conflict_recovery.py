"""Repeated synthetic concurrent commits fail closed and recover on restart."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture
from fastapi.testclient import TestClient

from personalcontext.app import create_app
from personalcontext.ingest.deletion.snapshot_scan import scan_snapshot
from personalcontext.ingest.deletion.store import load_store
from personalcontext.jobs.maintenance import PeriodicMaintenance


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionConflictRecoveryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_conflicts_stop_scheduler_and_restart_recovers_before_capture(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            await self.writer.close()
            clock, attempts = [1999, 1000], [0]
            def fast_maintenance(callback, *, interval, retry_interval):
                return PeriodicMaintenance(callback, interval=0.02, retry_interval=0.005)
            def scan(path, store, cancelled, expected):
                snapshot = scan_snapshot(path, store, cancelled, expected)
                attempts[0] += 1
                with closing(sqlite3.connect(path)) as connection:
                    quality = "estimated" if attempts[0] % 2 else "measured"
                    connection.execute("UPDATE events SET quality=?", (quality,))
                    connection.commit()
                return snapshot
            with (patch("personalcontext.app.PeriodicMaintenance", side_effect=fast_maintenance),
                  patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: clock[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: clock[1])):
                app = create_app(self.path, deletion_root=root)
                with (patch("personalcontext.ingest.deletion.snapshot_async.scan_snapshot", side_effect=scan),
                      self.assertRaisesRegex(RuntimeError, "changed repeatedly"),
                      TestClient(app, base_url="http://127.0.0.1:17890", client=("127.0.0.1", 1)) as client):
                    for _ in range(300):
                        with closing(sqlite3.connect(self.path)) as connection:
                            anchor = connection.execute("SELECT 1 FROM app_metadata "
                                "WHERE key='retention.anchor.monotonic.v1'").fetchone()
                        if anchor:
                            break
                        await asyncio.sleep(0.01)
                    self.assertTrue(anchor)
                    clock[:] = [2059, 1060]
                    for _ in range(500):
                        if app.state.scheduler.task.done():
                            break
                        await asyncio.sleep(0.01)
                    self.assertTrue(app.state.scheduler.task.done())
                    self.assertEqual(attempts[0], 3)
                    self.assertEqual(client.get("/readyz").status_code, 503)
                    self.assertTrue(app.state.capture_latch.is_paused())
                    self.assertEqual(len(load_store(root)[0]), 1)
                restarted = create_app(self.path, deletion_root=root)
                with TestClient(restarted, base_url="http://127.0.0.1:17890", client=("127.0.0.1", 1)) as client:
                    with closing(sqlite3.connect(self.path)) as connection:
                        self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone(), (1,))
                        self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone(), (1,))
                    self.assertTrue(restarted.state.capture_latch.is_paused())
                    self.assertIsNone(restarted.state.ingest_classifier)
                    self.assertEqual(client.get("/readyz").status_code, 200)
