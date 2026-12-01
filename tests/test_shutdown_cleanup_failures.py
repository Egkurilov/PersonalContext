"""A shutdown failure must not skip the remaining resource cleanup."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.app import create_app


class ShutdownCleanupFailureTests(unittest.IsolatedAsyncioTestCase):
    async def check_failure(self, fail_audit):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            lifespan = app.router.lifespan_context(app)
            await lifespan.__aenter__()
            audit, scheduler = app.state.audit_housekeeping, app.state.scheduler
            executor = app.state.owner_login._executor
            original_audit_stop = audit.stop

            async def fail_listener():
                raise RuntimeError("synthetic listener failure")

            async def fail_after_audit_stop():
                await original_audit_stop()
                raise RuntimeError("synthetic audit failure")

            target = audit if fail_audit else app.state.private_listener
            replacement = fail_after_audit_stop if fail_audit else fail_listener
            try:
                with (patch.object(target, "stop", side_effect=replacement),
                      self.assertRaisesRegex(RuntimeError, "synthetic .* failure")):
                    await lifespan.__aexit__(None, None, None)
                self.assertFalse(app.state.ready)
                self.assertTrue(app.state.capture_latch.is_paused())
                self.assertTrue(audit.task.done())
                self.assertTrue(executor._closed)
                self.assertTrue(scheduler.task.done())
                self.assertTrue(scheduler.writer.closed)
            finally:
                await original_audit_stop()
                await executor.close()
                await scheduler.stop()

    async def test_listener_failure_still_stops_other_resources(self):
        await self.check_failure(False)

    async def test_audit_failure_still_stops_executor_and_scheduler(self):
        await self.check_failure(True)
