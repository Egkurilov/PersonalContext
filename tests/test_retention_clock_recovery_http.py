"""Local owner confirmation gates clock recovery without exposing clock data."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_sources_http as fixture

from personalcontext.ingest.deletion.clock_recovery.http import _local
from personalcontext.ingest.deletion.retention_clock import RetentionClockError
from personalcontext.network.boundary import PrivateBoundary

BASE = "/api/v1/privacy/retention/clock"


class RetentionClockRecoveryHttpTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown

    def failed_task(self, error):
        async def make():
            future = asyncio.get_running_loop().create_future()
            future.set_exception(error)
            return future
        return self.client.portal.call(make)

    def test_owner_confirmation_and_clock_failure_are_required(self):
        scheduler = self.client.app.state.scheduler
        headers = self.owner_headers | {"X-PC-Confirmation": "verified-system-time"}
        self.assertEqual(self.client.get(BASE + "/status").json(), {"state": "unavailable"})
        self.assertEqual(self.client.post(BASE + "/recover", headers=headers).status_code, 409)
        failed = self.failed_task(RetentionClockError("synthetic"))
        with patch.object(scheduler, "task", failed), patch(
                "personalcontext.ingest.deletion.clock_recovery.http.recover_clock", return_value="ok") as recover:
            self.assertEqual(self.client.get(BASE + "/status").json(), {"state": "clock_error"})
            self.assertEqual(self.client.post(BASE + "/recover", headers=self.owner_headers).status_code, 403)
            self.assertEqual(self.client.post(BASE + "/recover", headers=headers | {"X-CSRF-Token": "bad"}).status_code, 403)
            self.assertEqual(self.client.post(BASE + "/recover", headers=headers).status_code, 204)
            self.assertEqual(self.client.get(BASE + "/status").json(), {"state": "restart_required"})
            self.assertEqual(self.client.post(BASE + "/recover", headers=headers).status_code, 409)
            self.assertEqual(recover.call_count, 1)

    def test_other_scheduler_failures_and_remote_boundary_are_denied(self):
        scheduler = self.client.app.state.scheduler
        failed = self.failed_task(RuntimeError("synthetic"))
        headers = self.owner_headers | {"X-PC-Confirmation": "verified-system-time"}
        with patch.object(scheduler, "task", failed):
            self.assertEqual(self.client.get(BASE + "/status").json(), {"state": "unavailable"})
            self.assertEqual(self.client.post(BASE + "/recover", headers=headers).status_code, 409)
        boundary = PrivateBoundary("192.168.1.1", "private.example", 443, ("192.168.1.0/24",))
        self.assertFalse(_local(SimpleNamespace(scope={"personalcontext.boundary": boundary})))
        self.client.cookies.clear()
        self.assertEqual(self.client.get(BASE + "/status").status_code, 401)
