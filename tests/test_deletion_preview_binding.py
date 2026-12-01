"""A mismatched or missing journal binding cannot authorize a preview."""

import sys
import unittest
from functools import partial

import test_deletion_confirm_http as fixture

from personalcontext.ingest.deletion.binding import _BINDING


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class PreviewBindingTests(unittest.TestCase):
    setUp = fixture.DeleteConfirmHttpTests.setUp
    tearDown = fixture.DeleteConfirmHttpTests.tearDown
    create = fixture.DeleteConfirmHttpTests.create
    enable_synthetic = fixture.DeleteConfirmHttpTests.enable_synthetic
    post = fixture.DeleteConfirmHttpTests.post
    prepare_event = fixture.DeleteConfirmHttpTests.prepare_event

    def test_incorrect_binding_fails_closed_and_pauses(self):
        device, _source, event = self.prepare_event()
        self.assertEqual(self.post(device, [event]).json()["results"], ["accepted"])
        writer = self.client.app.state.scheduler.writer
        def mismatch(db):
            value = db.execute("SELECT value FROM app_metadata WHERE key=?", (_BINDING,)).fetchone()[0]
            other = ("0" if value[0] != "0" else "1") + value[1:]
            db.execute("UPDATE app_metadata SET value=? WHERE key=?", (other, _BINDING))
        self.client.portal.call(partial(writer.submit, mismatch))
        result = self.client.post(fixture.PREVIEW, json={"event_id": event["event_id"], "scope": "event"},
                                  headers=self.owner_headers)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("events", result.text)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
