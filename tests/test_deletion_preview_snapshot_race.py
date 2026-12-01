"""A changed synthetic event cannot yield a preview from mixed snapshots."""

import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from unittest.mock import patch

import test_deletion_confirm_http as fixture

from personalcontext.ingest.deletion.preview.journal import _scan


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class PreviewSnapshotRaceTests(unittest.TestCase):
    setUp = fixture.DeleteConfirmHttpTests.setUp
    tearDown = fixture.DeleteConfirmHttpTests.tearDown
    create = fixture.DeleteConfirmHttpTests.create
    enable_synthetic = fixture.DeleteConfirmHttpTests.enable_synthetic
    post = fixture.DeleteConfirmHttpTests.post
    prepare_event = fixture.DeleteConfirmHttpTests.prepare_event

    def test_metadata_change_during_journal_scan_rejects_preview(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        started, release = threading.Event(), threading.Event()
        def delayed(*args):
            _scan(*args)
            started.set()
            release.wait(5)
        with (patch("personalcontext.ingest.deletion.preview.journal._scan", side_effect=delayed),
              ThreadPoolExecutor(max_workers=1) as pool):
            future = pool.submit(self.client.post, fixture.PREVIEW,
                json={"event_id": event["event_id"], "scope": "event"}, headers=self.owner_headers)
            try:
                self.assertTrue(started.wait(2))
                self.client.portal.call(partial(self.client.app.state.scheduler.writer.submit,
                    lambda db: db.execute("UPDATE events SET payload_json=? WHERE event_id=?",
                                          ('{"synthetic":"new"}', event["event_id"]))))
            finally:
                release.set()
            response = future.result(timeout=5)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("confirmation_token", response.text)
