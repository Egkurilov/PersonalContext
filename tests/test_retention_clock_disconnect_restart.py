"""A disconnected recovery still commits and restarts on a synthetic profile."""

import asyncio
import sqlite3
import sys
import threading
import time
import unittest
from contextlib import closing
from functools import partial
from unittest.mock import patch

import httpx
import test_ingest_transport_race as fixture
from fastapi.testclient import TestClient
from test_sources_http import CANDIDATE, ORIGIN

from personalcontext.app import create_app
from personalcontext.ingest.deletion.automatic import run_automatic_expiry
from personalcontext.ingest.deletion.clock_recovery.service import recover_clock
from personalcontext.ingest.deletion.retention_clock import RetentionClockError


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RecoveryDisconnectRestartTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    prepare_event = fixture.IngestTransportRaceTests.prepare_event
    post = fixture.IngestTransportRaceTests.post

    def test_disconnect_then_commit_and_restart(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        app, root = self.client.app, self.client.app.state.deletion_root
        scheduler, latch = app.state.scheduler, app.state.capture_latch
        path, token = scheduler.writer.path, self.client.cookies.get("pc_session")
        wall, mono = int(time.time()) - 2, int(time.monotonic()) + 1_000_000
        values = [("retention.clock.v1", str(wall)), ("retention.anchor.wall.v1", str(wall - 100)),
                  ("retention.anchor.monotonic.v1", str(mono - 100)), ("retention.monotonic.v1", str(mono))]
        entered, release = threading.Event(), threading.Event()
        headers = self.owner_headers | {"X-PC-Confirmation": "verified-system-time"}

        def delayed(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("synthetic test timed out")
            return recover_clock(*args, **kwargs)

        async def exercise():
            await scheduler.writer.submit(lambda db: db.executemany("INSERT INTO app_metadata(key,value) VALUES (?,?)", values))
            scheduler.maintenance.callback = partial(run_automatic_expiry, scheduler.writer, root=root, latch=latch)
            scheduler.maintenance.next_run = 0
            with self.assertRaises(RetentionClockError):
                await asyncio.wait_for(asyncio.shield(scheduler.task), 10)
            transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1000))
            async with httpx.AsyncClient(transport=transport, base_url=ORIGIN, cookies={"pc_session": token}) as client:
                with patch("personalcontext.ingest.deletion.clock_recovery.http.recover_clock", side_effect=delayed):
                    request = asyncio.create_task(client.post("/api/v1/privacy/retention/clock/recover", headers=headers))
                    try:
                        self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                        request.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await request
                        self.assertFalse(app.state.retention_clock_recovery_committed)
                    finally:
                        release.set()
                    await scheduler.writer.submit(lambda db: None)
                    self.assertTrue(app.state.retention_clock_recovery_committed)
                    self.assertTrue(latch.is_paused())
                    response = await client.get("/api/v1/privacy/retention/clock/status")
                    self.assertEqual(response.json(), {"state": "restart_required"})

        self.client.portal.call(exercise)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM security_audit WHERE event_type='deletion_recovery' "
                                        "AND actor='owner'").fetchone()[0], 1)
        self.client.__exit__(None, None, None)
        self.client = TestClient(create_app(path, deletion_root=root), base_url=ORIGIN, client=("127.0.0.1", 1000))
        self.client.__enter__()
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
        self.assertEqual(self.client.post("/api/v1/auth/login", json={"password": CANDIDATE},
                                         headers={"Origin": ORIGIN}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/privacy/retention/status").json(), {"state": "scheduled"})
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)
