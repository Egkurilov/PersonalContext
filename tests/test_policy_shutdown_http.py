"""Owner policy updates must not undo the local shutdown pause."""

import asyncio
import threading
import unittest
from functools import partial

import test_policy_latch_http as fixture


class PolicyShutdownHttpTests(unittest.TestCase):
    setUp = fixture.PolicyLatchHttpTests.setUp
    tearDown = fixture.PolicyLatchHttpTests.tearDown

    def test_application_shutdown_blocks_policy_resume(self):
        self.app.state.ready = False
        self.app.state.capture_latch.pause()
        result = self.client.patch("/api/v1/privacy/policy", json=self.draft, headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["local_paused"])
        self.assertTrue(self.app.state.capture_latch.is_paused())

    def test_stopping_scheduler_with_running_handler_blocks_resume(self):
        started, release = threading.Event(), threading.Event()
        scheduler = self.app.state.scheduler

        async def handler(_key):
            started.set()
            await asyncio.to_thread(release.wait)

        scheduler.handlers["synthetic"] = handler
        self.client.portal.call(partial(scheduler.enqueue, "synthetic", "synthetic-job"))
        self.assertTrue(started.wait(5))
        try:
            self.client.portal.call(scheduler.stopping.set)
            self.assertFalse(scheduler.task.done())
            self.app.state.capture_latch.pause()
            result = self.client.patch("/api/v1/privacy/policy", json=self.draft, headers=self.headers)
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.json()["local_paused"])
            self.assertTrue(self.app.state.capture_latch.is_paused())
        finally:
            release.set()
