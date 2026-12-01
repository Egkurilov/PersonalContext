"""Application lifespan registers the automatic retention callback."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from personalcontext.app import create_app


class RetentionAppWiringTests(unittest.TestCase):
    def test_lifespan_runs_retention_and_keeps_collector_disabled(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "personalcontext.ingest.deletion.automatic._prepare_scheduled", return_value=None
        ) as expiry:
            app = create_app(Path(directory) / "synthetic.db")
            with TestClient(app, base_url="http://127.0.0.1:17890", client=("127.0.0.1", 1)) as client:
                for _ in range(100):
                    if expiry.called:
                        break
                    time.sleep(0.01)
                self.assertTrue(expiry.called)
                self.assertEqual(client.get("/readyz").status_code, 200)
                self.assertIsNone(app.state.ingest_classifier)
                self.assertTrue(app.state.capture_latch.is_paused())

    def test_retention_failure_marks_app_unready_and_keeps_capture_paused(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "personalcontext.ingest.deletion.automatic._prepare_scheduled", side_effect=ValueError("synthetic")
        ):
            app = create_app(Path(directory) / "synthetic.db")
            with (self.assertRaises(ValueError),
                  TestClient(app, base_url="http://127.0.0.1:17890", client=("127.0.0.1", 1)) as client):
                for _ in range(100):
                    if app.state.scheduler.task.done():
                        break
                    time.sleep(0.01)
                self.assertTrue(app.state.scheduler.task.done())
                self.assertEqual(client.get("/readyz").status_code, 503)
                self.assertTrue(app.state.capture_latch.is_paused())
                self.assertIsNone(app.state.ingest_classifier)
