"""A real scheduler drains multiple protected synthetic expiry batches."""

import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.automatic import (
    automatic_expiry,
    run_automatic_expiry,
)
from personalcontext.ingest.deletion.store import load_store
from personalcontext.jobs.maintenance import PeriodicMaintenance
from personalcontext.jobs.scheduler import Scheduler


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionBacklogTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def test_full_batch_schedules_next_pass_without_waiting_normal_interval(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            first = await self.setup_journal_and_events(root)

            def insert(connection):
                for index in range(400):
                    event = str(uuid.uuid4())
                    job = "event:" + event
                    connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')",
                                       (job, "event.normalize.v1"))
                    connection.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,"
                        "schema_version,kind,started_at,ended_at,duration_ms,observed_at,timezone,granularity,quality,"
                        "policy_version,consent_scope,payload_json,provenance_json,received_at,expires_at,job_key) "
                        "SELECT ?,device_id,source_id,?,body_hash,schema_version,kind,started_at,ended_at,duration_ms,"
                        "observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                        "provenance_json,received_at,2000,? FROM events WHERE event_id=?",
                        (event, f"synthetic-{index}", job, first["event_id"]))

            await self.writer.submit(insert)
            with patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", return_value=1000):
                self.assertEqual(await self.writer.submit(partial(automatic_expiry, root=root, latch=self.latch, now=1999)), 0)
            await self.writer.close()
            scheduler = Scheduler(self.path, {}, poll_interval=0.01)
            self.writer = scheduler.writer
            scheduler.maintenance = PeriodicMaintenance(
                partial(run_automatic_expiry, self.writer, root=root, latch=self.latch), interval=30, retry_interval=0.05)
            try:
                with (patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", return_value=1060),
                      patch("personalcontext.ingest.deletion.automatic._wall_seconds", return_value=2059)):
                    await scheduler.start()
                    async with asyncio.timeout(60):
                        while True:
                            with closing(sqlite3.connect(self.path)) as reader:
                                counts = tuple(reader.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                                               for table in ("events", "jobs"))
                            if counts == (1, 1):
                                break
                            await asyncio.sleep(0.05)
                    self.assertEqual(len(load_store(root)[0]), 401)
                    self.assertTrue(self.latch.is_paused())
            finally:
                await scheduler.stop()
