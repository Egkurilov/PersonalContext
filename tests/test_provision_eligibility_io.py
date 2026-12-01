"""A stuck filesystem check retains its admission slot after timeout."""

import asyncio
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from personalcontext.ingest.deletion.provision import directory_async


class ProvisionEligibilityIoTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_does_not_release_a_still_running_check(self):
        started, release = threading.Event(), threading.Event()

        def delayed(_root):
            started.set()
            if not release.wait(5):
                raise RuntimeError("synthetic timeout")
            return "ready"

        try:
            with (patch.object(directory_async, "directory_state", side_effect=delayed),
                  patch.object(directory_async, "_TIMEOUT", 0.05)):
                task = asyncio.create_task(directory_async.check_directory(Path("synthetic")))
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                with self.assertRaises(TimeoutError):
                    await task
                with self.assertRaises(RuntimeError):
                    await directory_async.check_directory(Path("synthetic"))
                release.set()
                async with asyncio.timeout(2):
                    while not directory_async._SLOT.acquire(blocking=False):
                        await asyncio.sleep(0.01)
                directory_async._SLOT.release()
                self.assertEqual(await directory_async.check_directory(Path("synthetic")), "ready")
        finally:
            release.set()

    async def test_cancelled_check_keeps_slot_until_failure_settles(self):
        started, release = threading.Event(), threading.Event()
        errors = []
        loop = asyncio.get_running_loop()
        previous = loop.get_exception_handler()
        loop.set_exception_handler(lambda _loop, context: errors.append(context))

        def delayed(_root):
            started.set()
            release.wait(5)
            raise RuntimeError("synthetic filesystem failure")

        try:
            with patch.object(directory_async, "directory_state", side_effect=delayed):
                task = asyncio.create_task(directory_async.check_directory(Path("synthetic")))
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                with self.assertRaises(RuntimeError):
                    await directory_async.check_directory(Path("synthetic"))
                release.set()
                async with asyncio.timeout(2):
                    while not directory_async._SLOT.acquire(blocking=False):
                        await asyncio.sleep(0.01)
                directory_async._SLOT.release()
                await asyncio.sleep(0)
                self.assertEqual(errors, [])
        finally:
            release.set()
            loop.set_exception_handler(previous)
