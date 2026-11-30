"""Application lifespan runs actual expiry on a protected synthetic profile."""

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
from personalcontext.ingest.deletion.store import load_store
from personalcontext.jobs.maintenance import PeriodicMaintenance


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionFullAppTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_real_lifespan_processes_expired_synthetic_event(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            await self.setup_journal_and_events(root)
            await self.writer.close()
            clock = [1999, 1000]
            def fast_maintenance(callback, *, interval, retry_interval):
                self.assertEqual(interval, 60)
                self.assertEqual(retry_interval, 1)
                return PeriodicMaintenance(callback, interval=0.02, retry_interval=0.005)
            with (patch("personalcontext.app.PeriodicMaintenance", side_effect=fast_maintenance),
                  patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=lambda: clock[0]),
                  patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=lambda: clock[1])):
                app = create_app(self.path, deletion_root=root)
                with TestClient(app, base_url="http://127.0.0.1:17890", client=("127.0.0.1", 1)) as client:
                    for _ in range(200):
                        with closing(sqlite3.connect(self.path)) as db:
                            anchor = db.execute("SELECT 1 FROM app_metadata WHERE key='retention.anchor.monotonic.v1'").fetchone()
                        if anchor:
                            break
                        await asyncio.sleep(0.01)
                    self.assertTrue(anchor)
                    clock[:] = [2059, 1060]
                    for _ in range(200):
                        with closing(sqlite3.connect(self.path)) as db:
                            count = db.execute("SELECT count(*) FROM events").fetchone()[0]
                        if count == 1:
                            break
                        await asyncio.sleep(0.01)
                    self.assertEqual(count, 1)
                    self.assertEqual(len(load_store(root)[0]), 1)
                    self.assertEqual(client.get("/readyz").status_code, 200)
                    self.assertTrue(app.state.capture_latch.is_paused())
                    self.assertIsNone(app.state.ingest_classifier)
