"""A revocation racing confirmation must suppress a positive result."""

import asyncio
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import test_ingest_confirmation_http as fixture

import personalcontext.ingest.transport.http as ingest_http


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestConfirmationRaceTests(unittest.TestCase):
    setUp = fixture.IngestConfirmationHttpTests.setUp
    tearDown = fixture.IngestConfirmationHttpTests.tearDown
    create = fixture.IngestConfirmationHttpTests.create
    enable_synthetic = fixture.IngestConfirmationHttpTests.enable_synthetic
    post = fixture.IngestConfirmationHttpTests.post
    confirm = fixture.IngestConfirmationHttpTests.confirm
    configure = fixture.IngestConfirmationHttpTests.configure

    def exercise(self, action):
        device, _other, _source, event = self.configure()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        entered, release = threading.Event(), threading.Event()
        original = ingest_http.submit_journal_guarded_batch

        async def hold(*args, **kwargs):
            entered.set()
            if not await asyncio.to_thread(release.wait, 10):
                raise TimeoutError("Synthetic confirmation barrier timed out")
            return await original(*args, **kwargs)

        with patch.object(ingest_http, "submit_journal_guarded_batch", side_effect=hold), ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.confirm, device, [event])
            try:
                self.assertTrue(entered.wait(5))
                path = (f"/api/v1/devices/{device['device_id']}/revoke" if action == "revoke"
                        else "/api/v1/privacy/pause")
                self.assertEqual(self.client.post(path, headers=self.owner_headers).status_code, 204)
            finally:
                release.set()
            self.assertEqual(pending.result(timeout=10).json(), {"confirmed": [False]})

    def test_device_revoked_after_classification_cannot_confirm(self):
        self.exercise("revoke")

    def test_pause_after_classification_cannot_confirm(self):
        self.exercise("pause")
