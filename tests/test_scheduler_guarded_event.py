"""Connect a synthetic scheduler lease to the actual protected event commit."""

import asyncio
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.jobs.event_guard.commit import submit_guarded_event_commit
from personalcontext.jobs.scheduler import Scheduler
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class SchedulerGuardedEventTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit

    async def asyncTearDown(self):
        if getattr(self, "scheduler", None) is not None:
            await self.scheduler.stop()
        await fixture.WebVisitGuardTests.asyncTearDown(self)

    async def run_event(self, marked):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            if marked:
                append_identity(root, self.event["event_id"], self.source, self.event["source_event_key"])
            await self.writer.close()
            done = asyncio.Event()
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")

            def operation(connection):
                connection.execute("INSERT INTO app_metadata(key,value) VALUES ('synthetic-result','ok')")
                return True

            async def handler(key, token):
                result = await submit_guarded_event_commit(self.scheduler.writer, self.latch, key.removeprefix("event:"),
                    token, context, operation, root=root, clock=lambda: datetime.fromtimestamp(1017, UTC))
                done.set()
                return result is True

            self.scheduler = Scheduler(self.path, {}, leased_handlers={"event.normalize.v1": handler}, poll_interval=0.01)
            self.writer = self.scheduler.writer
            with patch("personalcontext.jobs.repository.time.time", return_value=1016):
                await self.scheduler.start()
                await asyncio.wait_for(done.wait(), 3)
                for _ in range(100):
                    state = await self.writer.submit(lambda c: c.execute("SELECT status FROM jobs").fetchone()[0])
                    if state != "running":
                        break
                    await asyncio.sleep(0.01)
                count = await self.writer.submit(lambda c: c.execute(
                    "SELECT count(*) FROM app_metadata WHERE key='synthetic-result'").fetchone()[0])
                await self.scheduler.stop()
                self.scheduler = None
            return state, count

    async def test_allowed_event_commits_and_completes(self):
        self.assertEqual(await self.run_event(False), ("done", 1))

    async def test_marked_event_does_not_commit_or_complete(self):
        self.assertEqual(await self.run_event(True), ("pending", 0))
