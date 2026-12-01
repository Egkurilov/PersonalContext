"""Shutdown must pause capture before awaiting listener shutdown."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.app import create_app


class ShutdownPauseOrderTests(unittest.IsolatedAsyncioTestCase):
    async def test_pause_precedes_wait_for_listener(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / "context.db")
            lifespan = app.router.lifespan_context(app)
            await lifespan.__aenter__()
            entered, release = asyncio.Event(), asyncio.Event()

            async def stop_listener():
                entered.set()
                await release.wait()

            self.assertTrue(app.state.capture_latch.resume_if_unchanged(app.state.capture_latch.generation()))
            with patch.object(app.state.private_listener, "stop", side_effect=stop_listener):
                shutdown = asyncio.create_task(lifespan.__aexit__(None, None, None))
                try:
                    await asyncio.wait_for(entered.wait(), 2)
                    self.assertFalse(app.state.ready)
                    self.assertTrue(app.state.capture_latch.is_paused())
                finally:
                    release.set()
                    await asyncio.wait_for(shutdown, 5)
