"""The application exposes but never invokes the session guard during startup."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from personalcontext.app import create_app


class GuardAppTests(unittest.TestCase):
    def test_lifespan_does_not_query_session_or_enable_classifier(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "personalcontext.app.current_session_unlocked", side_effect=AssertionError("unexpected")
        ) as guard:
            app = create_app(Path(directory) / "synthetic.db")
            with TestClient(app, base_url="http://127.0.0.1:17890", client=("127.0.0.1", 1)) as client:
                self.assertEqual(client.get("/readyz").status_code, 200)
                self.assertTrue(callable(app.state.windows_session_guard))
                self.assertIs(app.state.windows_session_guard, guard)
                self.assertIsNone(app.state.ingest_classifier)
                self.assertTrue(app.state.capture_latch.is_paused())
                guard.assert_not_called()
