"""Resources already constructed must close if a later constructor fails."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.app import create_app
from personalcontext.auth.password_executor import PasswordExecutor
from personalcontext.jobs.scheduler import Scheduler


class StartupConstructionCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def check_failure(self, fail_executor):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            resources = {}

            def scheduler_factory(*args, **kwargs):
                resources["scheduler"] = Scheduler(*args, **kwargs)
                return resources["scheduler"]

            def executor_factory(*args, **kwargs):
                if fail_executor:
                    raise RuntimeError("synthetic executor construction failure")
                resources["executor"] = PasswordExecutor(*args, **kwargs)
                return resources["executor"]

            try:
                with (patch("personalcontext.app.Scheduler", side_effect=scheduler_factory),
                      patch("personalcontext.app.PasswordExecutor", side_effect=executor_factory),
                      patch("personalcontext.app.AuditHousekeeping", side_effect=RuntimeError("synthetic audit construction failure")),
                      self.assertRaisesRegex(RuntimeError, "synthetic .* construction failure")):
                    await app.router.lifespan_context(app).__aenter__()
                self.assertTrue(resources["scheduler"].writer.closed)
                if not fail_executor:
                    self.assertTrue(resources["executor"]._closed)
                self.assertTrue(app.state.capture_latch.is_paused())
            finally:
                if "executor" in resources:
                    await resources["executor"].close()
                if "scheduler" in resources:
                    await resources["scheduler"].stop()

    async def test_executor_construction_failure_closes_writer(self):
        await self.check_failure(True)

    async def test_audit_construction_failure_closes_executor_and_writer(self):
        await self.check_failure(False)

    async def test_cancelled_start_closes_constructed_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            entered = asyncio.Event()
            resources = {}

            def scheduler_factory(*args, **kwargs):
                resources["scheduler"] = Scheduler(*args, **kwargs)
                return resources["scheduler"]

            def executor_factory(*args, **kwargs):
                resources["executor"] = PasswordExecutor(*args, **kwargs)
                return resources["executor"]

            async def waiting_start(_scheduler):
                entered.set()
                await asyncio.Event().wait()

            with (patch("personalcontext.app.Scheduler", side_effect=scheduler_factory),
                  patch("personalcontext.app.PasswordExecutor", side_effect=executor_factory),
                  patch.object(Scheduler, "start", new=waiting_start)):
                task = asyncio.create_task(app.router.lifespan_context(app).__aenter__())
                await asyncio.wait_for(entered.wait(), 2)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertTrue(resources["executor"]._closed)
            self.assertTrue(resources["scheduler"].writer.closed)
            self.assertTrue(app.state.capture_latch.is_paused())
