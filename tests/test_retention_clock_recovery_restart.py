"""A real synthetic scheduler clock failure can be reanchored and restarted."""

import asyncio
import sqlite3
import sys
import time
import unittest
from contextlib import closing
from functools import partial

import test_ingest_transport_race as fixture
from fastapi.testclient import TestClient
from test_sources_http import CANDIDATE, ORIGIN

from personalcontext.app import create_app
from personalcontext.ingest.deletion.automatic import run_automatic_expiry
from personalcontext.ingest.deletion.retention_clock import RetentionClockError


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionClockRecoveryRestartTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    prepare_event = fixture.IngestTransportRaceTests.prepare_event
    post = fixture.IngestTransportRaceTests.post

    def test_owner_reanchors_after_actual_scheduler_failure_and_restarts(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        app, root = self.client.app, self.client.app.state.deletion_root
        path, scheduler, latch = app.state.scheduler.writer.path, app.state.scheduler, app.state.capture_latch
        wall, mono = int(time.time()) - 2, int(time.monotonic()) + 1_000_000
        values = [("retention.clock.v1", str(wall)), ("retention.anchor.wall.v1", str(wall - 100)),
                  ("retention.anchor.monotonic.v1", str(mono - 100)), ("retention.monotonic.v1", str(mono))]
        async def fail_scheduler():
            await scheduler.writer.submit(lambda db: db.executemany("INSERT INTO app_metadata(key,value) VALUES (?,?)", values))
            scheduler.maintenance.callback = partial(run_automatic_expiry, scheduler.writer, root=root, latch=latch)
            scheduler.maintenance.next_run = 0
            try:
                await asyncio.wait_for(asyncio.shield(scheduler.task), 10)
            except RetentionClockError:
                return
            raise AssertionError("Synthetic retention clock did not fail")
        self.client.portal.call(fail_scheduler)
        self.assertTrue(latch.is_paused())
        base = "/api/v1/privacy/retention/clock"
        self.assertEqual(self.client.get(base + "/status").json(), {"state": "clock_error"})
        headers = self.owner_headers | {"X-PC-Confirmation": "verified-system-time"}
        self.assertEqual(self.client.post(base + "/recover", headers=headers).status_code, 204)
        self.assertTrue(latch.is_paused())
        self.assertEqual(self.client.get(base + "/status").json(), {"state": "restart_required"})
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)
        self.client.__exit__(None, None, None)
        self.client = TestClient(create_app(path, deletion_root=root), base_url=ORIGIN, client=("127.0.0.1", 1000))
        self.client.__enter__()
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
        login = self.client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers={"Origin": ORIGIN})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/privacy/retention/status").json(), {"state": "scheduled"})
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)
