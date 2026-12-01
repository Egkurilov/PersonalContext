"""A timed-out synthetic read drops its accumulated body while cleanup is blocked."""

import asyncio
import builtins
import unittest
from unittest.mock import patch

from personalcontext.ingest.transport.stream import BodyReadTimeout, read_active_body
from personalcontext.privacy.runtime.latch import CaptureLatch


class DetachedBufferTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_clears_buffer_and_uncancelled_late_chunk_is_discarded(self):
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        release, entered, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
        buffers, detached = [], []

        def capture_buffer():
            value = builtins.bytearray()
            buffers.append(value)
            return value

        async def chunks():
            try:
                yield b"synthetic-private-canary"
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    task = asyncio.current_task()
                    if task is not None:
                        task.uncancel()
                    await release.wait()
                    yield b"synthetic-late"
            finally:
                closed.set()

        with (patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 0.02),
              patch("personalcontext.ingest.transport.stream.bytearray", capture_buffer, create=True)):
            request = asyncio.create_task(read_active_body(chunks(), latch, latch.ticket(), on_detached=detached.append))
            try:
                await asyncio.wait_for(entered.wait(), 1)
                with self.assertRaises(BodyReadTimeout):
                    await request
                self.assertEqual(len(detached), 1)
                self.assertFalse(detached[0].done())
                self.assertEqual(len(buffers), 1)
                self.assertEqual(buffers[0], b"")
            finally:
                release.set()
                await asyncio.wait_for(closed.wait(), 1)
                if detached:
                    with self.assertRaises(asyncio.CancelledError):
                        await detached[0]
        self.assertEqual(buffers[0], b"")

    async def test_cancelled_request_clears_buffer_before_stream_finishes(self):
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        release, entered, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
        buffers, detached = [], []

        def capture_buffer():
            value = builtins.bytearray()
            buffers.append(value)
            return value

        async def chunks():
            try:
                yield b"synthetic-private-canary"
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    await release.wait()
            finally:
                closed.set()

        with patch("personalcontext.ingest.transport.stream.bytearray", capture_buffer, create=True):
            request = asyncio.create_task(read_active_body(chunks(), latch, latch.ticket(), on_detached=detached.append))
            try:
                await asyncio.wait_for(entered.wait(), 1)
                self.assertEqual(buffers[0], b"synthetic-private-canary")
                request.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await request
                self.assertFalse(detached[0].done())
                self.assertEqual(buffers[0], b"")
            finally:
                release.set()
                await asyncio.wait_for(closed.wait(), 1)
                if detached:
                    with self.assertRaises(asyncio.CancelledError):
                        await detached[0]
