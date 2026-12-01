"""Status admission spans the final privacy check, including cancellation."""

import asyncio
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_job_status_concurrency as fixture

from personalcontext.jobs import status_http, status_snapshot


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class StatusAdmissionTests(unittest.TestCase):
    setUp = fixture.JobStatusConcurrencyTests.setUp
    tearDown = fixture.JobStatusConcurrencyTests.tearDown
    create = fixture.JobStatusConcurrencyTests.create
    enable_synthetic = fixture.JobStatusConcurrencyTests.enable_synthetic
    prepare = fixture.JobStatusConcurrencyTests.prepare

    def test_second_request_cannot_hold_journal_during_first_final_check(self):
        self.prepare()
        completed, release_first = threading.Event(), threading.Event()
        second_inside, release_second = threading.Event(), threading.Event()
        original_scan, original_visibility = status_http.scan, status_snapshot.load_visibility
        generation = self.client.app.state.capture_latch.generation()
        calls = 0

        def slow_scan(*args):
            result = original_scan(*args)
            completed.set()
            if not release_first.wait(10):
                raise RuntimeError("Synthetic scan timeout")
            return result

        def slow_visibility(connection):
            nonlocal calls
            calls += 1
            if calls == 2:
                second_inside.set()
                if not release_second.wait(10):
                    raise RuntimeError("Synthetic visibility timeout")
            return original_visibility(connection)

        with (patch.object(status_http, "scan", side_effect=slow_scan),
              patch.object(status_snapshot, "load_visibility", side_effect=slow_visibility),
              ThreadPoolExecutor(max_workers=2) as pool):
            first = pool.submit(self.client.get, "/api/v1/jobs/status")
            try:
                self.assertTrue(completed.wait(10))
                second = pool.submit(self.client.get, "/api/v1/jobs/status")
                if second_inside.wait(1):
                    release_first.set()
                    first_response = first.result(timeout=5)
                    release_second.set()
                    second_response = second.result(timeout=5)
                else:
                    second_response = second.result(timeout=5)
                    release_first.set()
                    first_response = first.result(timeout=5)
            finally:
                release_first.set()
                release_second.set()
        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 503)
        self.assertEqual(self.client.app.state.capture_latch.generation(), generation)


class StatusCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_request_keeps_slot_until_reader_really_exits(self):
        started, release = threading.Event(), threading.Event()
        writer = SimpleNamespace(path=Path("unused"))
        errors = []
        loop = asyncio.get_running_loop()
        prior = loop.get_exception_handler()
        loop.set_exception_handler(lambda _loop, context: errors.append(context))

        def slow(*_args):
            started.set()
            if not release.wait(10):
                raise RuntimeError("Synthetic reader timeout")
            raise RuntimeError("Synthetic reader failure")

        try:
            with patch.object(status_http, "scan", side_effect=slow):
                task = asyncio.create_task(status_http._guarded_count(writer, None, object()))
                self.assertTrue(await asyncio.to_thread(started.wait, 5))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                with self.assertRaisesRegex(RuntimeError, "reader busy"):
                    await status_http._guarded_count(writer, None, object())
                release.set()
                async with asyncio.timeout(5):
                    while status_http._TASKS:
                        await asyncio.sleep(0.01)
            with patch.object(status_http, "scan", return_value=None):
                self.assertIsNone(await status_http._guarded_count(writer, None, object()))
            self.assertEqual(errors, [])
        finally:
            release.set()
            loop.set_exception_handler(prior)
