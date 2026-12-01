"""A failure during startup cleanup must not skip remaining resources."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.app import create_app
from personalcontext.audit.retention import AuditHousekeeping
from personalcontext.auth.owner_login import OwnerLogin
from personalcontext.auth.password_executor import PasswordExecutor
from personalcontext.jobs.scheduler import Scheduler


class StartupCleanupFailureTests(unittest.IsolatedAsyncioTestCase):
    async def check_failure(self, fail_audit):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            resources = {}

            def scheduler_factory(*args, **kwargs):
                resources["scheduler"] = Scheduler(*args, **kwargs)
                return resources["scheduler"]

            def executor_factory(*args, **kwargs):
                resources["executor"] = PasswordExecutor(*args, **kwargs)
                return resources["executor"]

            def audit_factory(*args, **kwargs):
                resources["audit"] = AuditHousekeeping(*args, **kwargs)
                return resources["audit"]

            async def fail_after_audit_stop(instance):
                await AuditHousekeeping.stop(instance)
                raise RuntimeError("synthetic audit cleanup failure")

            async def fail_after_executor_close(instance):
                await PasswordExecutor.close(instance)
                raise RuntimeError("synthetic executor cleanup failure")

            def create_audit(*args, **kwargs):
                audit = audit_factory(*args, **kwargs)
                if fail_audit:
                    audit.stop = lambda: fail_after_audit_stop(audit)
                return audit

            def create_executor(*args, **kwargs):
                executor = executor_factory(*args, **kwargs)
                if not fail_audit:
                    executor.close = lambda: fail_after_executor_close(executor)
                return executor

            try:
                with (patch("personalcontext.app.Scheduler", side_effect=scheduler_factory),
                      patch("personalcontext.app.PasswordExecutor", side_effect=create_executor),
                      patch("personalcontext.app.AuditHousekeeping", side_effect=create_audit),
                      patch.object(OwnerLogin, "create", side_effect=RuntimeError("synthetic startup failure")),
                      self.assertRaisesRegex(RuntimeError, "synthetic .* cleanup failure")):
                    await app.router.lifespan_context(app).__aenter__()
                self.assertTrue(resources["audit"].task.done())
                self.assertTrue(resources["executor"]._closed)
                self.assertTrue(resources["scheduler"].writer.closed)
                self.assertTrue(resources["scheduler"].task.done())
                self.assertTrue(app.state.capture_latch.is_paused())
            finally:
                if "audit" in resources:
                    await AuditHousekeeping.stop(resources["audit"])
                if "executor" in resources:
                    await PasswordExecutor.close(resources["executor"])
                if "scheduler" in resources:
                    await resources["scheduler"].stop()

    async def test_audit_cleanup_failure_does_not_skip_other_resources(self):
        await self.check_failure(True)

    async def test_executor_cleanup_failure_does_not_skip_scheduler(self):
        await self.check_failure(False)
