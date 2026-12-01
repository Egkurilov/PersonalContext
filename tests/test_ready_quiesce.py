"""Readiness must drop before a running scheduler has finished quiescing."""

import asyncio
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path

from fastapi.testclient import TestClient

from personalcontext.app import create_app


class ReadinessQuiesceTests(unittest.TestCase):
    def test_running_handler_keeps_health_but_not_readiness_during_quiescence(self):
        started, release = threading.Event(), threading.Event()

        async def handler(_key):
            started.set()
            await asyncio.to_thread(release.wait)

        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            with TestClient(app, base_url="http://127.0.0.1:17890", client=("127.0.0.1", 1234)) as client:
                scheduler = app.state.scheduler
                scheduler.handlers["synthetic"] = handler
                client.portal.call(partial(scheduler.enqueue, "synthetic", "synthetic-job"))
                self.assertTrue(started.wait(5))
                stopping = client.portal.start_task_soon(partial(scheduler.quiesce, timeout=5,
                                                                  latch=app.state.capture_latch))
                try:
                    client.portal.call(scheduler.stopping.wait)
                    self.assertFalse(scheduler.task.done())
                    self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
                    response = client.get("/readyz")
                    self.assertEqual((response.status_code, response.json()), (503, {"status": "unavailable"}))
                finally:
                    release.set()
                    self.assertTrue(stopping.result(timeout=5))
