"""A failure creating retention maintenance must close the constructed writer."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.app import create_app
from personalcontext.jobs.scheduler import Scheduler


class MaintenanceStartupCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_maintenance_construction_failure_closes_writer(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            resources = {}

            def scheduler_factory(*args, **kwargs):
                resources["scheduler"] = Scheduler(*args, **kwargs)
                return resources["scheduler"]

            try:
                with (patch("personalcontext.app.Scheduler", side_effect=scheduler_factory),
                      patch("personalcontext.app.PeriodicMaintenance", side_effect=RuntimeError("synthetic failure")),
                      self.assertRaisesRegex(RuntimeError, "synthetic failure")):
                    await app.router.lifespan_context(app).__aenter__()
                self.assertTrue(resources["scheduler"].writer.closed)
                self.assertTrue(app.state.capture_latch.is_paused())
            finally:
                if "scheduler" in resources:
                    await resources["scheduler"].stop()
