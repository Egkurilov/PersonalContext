"""Noncritical policy reads must not turn admission overload into storage failure."""

import queue
import sqlite3
import unittest
from unittest.mock import patch

import test_policy_http as fixture

from personalcontext.privacy.policy_status import policy_snapshot


class PolicyStatusOverloadTests(unittest.TestCase):
    setUp = fixture.PolicyHttpTests.setUp
    tearDown = fixture.PolicyHttpTests.tearDown

    def test_rejected_status_read_is_unavailable_without_pausing_capture(self):
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=self.draft, headers=self.headers).status_code, 200)
        app = self.client.app
        writer, latch = app.state.scheduler.writer, app.state.capture_latch
        self.assertFalse(latch.is_paused())
        generation = latch.generation()
        original = writer.queue.put_nowait

        def overload_only_status(item):
            operation, _future = item
            if getattr(operation, "func", None) is policy_snapshot:
                raise queue.Full
            return original(item)

        self.client._transport.raise_server_exceptions = False
        with patch.object(writer.queue, "put_nowait", side_effect=overload_only_status):
            response = self.client.get("/api/v1/privacy/policy")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"error": "unavailable"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertFalse(latch.is_paused())
        self.assertEqual(latch.generation(), generation)
        self.assertEqual(self.client.get("/api/v1/privacy/policy").status_code, 200)

    def test_admitted_storage_failure_still_pauses_capture(self):
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=self.draft, headers=self.headers).status_code, 200)
        latch = self.client.app.state.capture_latch
        self.assertFalse(latch.is_paused())
        with patch("personalcontext.privacy.policy_status.load_policy", side_effect=sqlite3.OperationalError("synthetic")):
            response = self.client.get("/api/v1/privacy/policy")
        self.assertEqual(response.status_code, 503)
        self.assertTrue(latch.is_paused())
