"""A disconnected owner cannot make a committed recovery look uncommitted."""

import asyncio
import threading
import unittest
from concurrent.futures import Future
from functools import partial
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import test_sources_http as fixture

from personalcontext.ingest.deletion.clock_recovery.lifecycle import mark_completed
from personalcontext.ingest.deletion.retention_clock import RetentionClockError

BASE = "/api/v1/privacy/retention/clock"


class RecoveryCancellationTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown

    def test_disconnect_after_admission_records_committed_result(self):
        app, scheduler = self.client.app, self.client.app.state.scheduler
        entered, release = threading.Event(), threading.Event()
        token = self.client.cookies.get("pc_session")
        headers = self.owner_headers | {"X-PC-Confirmation": "verified-system-time"}

        def delayed(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("synthetic test timed out")
            return "ok"

        async def exercise():
            future = asyncio.get_running_loop().create_future()
            future.set_exception(RetentionClockError("synthetic"))
            with patch.object(scheduler, "task", future), patch(
                    "personalcontext.ingest.deletion.clock_recovery.http.recover_clock", side_effect=delayed):
                transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1000))
                async with httpx.AsyncClient(transport=transport, base_url=fixture.ORIGIN,
                                             cookies={"pc_session": token}) as client:
                    request = asyncio.create_task(client.post(BASE + "/recover", headers=headers))
                    try:
                        self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                        request.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await request
                        self.assertTrue(app.state.retention_clock_recovery_attempted)
                        self.assertTrue(app.state.capture_latch.is_paused())
                    finally:
                        release.set()
                    await scheduler.writer.submit(lambda db: None)
                    self.assertTrue(app.state.retention_clock_recovery_committed)
                    self.assertEqual((await client.get(BASE + "/status")).json(), {"state": "restart_required"})
                    self.assertEqual((await client.post(BASE + "/recover", headers=headers)).status_code, 409)

        self.client.portal.call(exercise)


class RecoveryCompletionTests(unittest.TestCase):
    def test_only_successful_writer_completion_marks_recovery(self):
        for outcome in ("cancelled", "exception", "forbidden", "conflict", "ok"):
            with self.subTest(outcome=outcome):
                app = SimpleNamespace(state=SimpleNamespace(retention_clock_recovery_committed=False))
                future = Future()
                future.add_done_callback(partial(mark_completed, app))
                if outcome == "cancelled":
                    future.cancel()
                elif outcome == "exception":
                    future.set_exception(RuntimeError("synthetic"))
                else:
                    future.set_result(outcome)
                self.assertEqual(app.state.retention_clock_recovery_committed, outcome == "ok")
