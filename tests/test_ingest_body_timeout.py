"""Synthetic body streams cannot occupy ingest indefinitely."""

import asyncio
import unittest
from unittest.mock import patch

from personalcontext.ingest.transport.body import MAX_BODY_BYTES, BodyLimitExceeded
from personalcontext.ingest.transport.stream import read_active_body
from personalcontext.privacy.runtime.latch import CaptureLatch


class IngestBodyTimeoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_oversized_stream_is_closed_before_rejection(self):
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        closed = asyncio.Event()

        async def chunks():
            try:
                yield b"x" * (MAX_BODY_BYTES + 1)
            finally:
                closed.set()

        with self.assertRaises(BodyLimitExceeded):
            await read_active_body(chunks(), latch, latch.ticket())
        self.assertTrue(closed.is_set())

    async def test_partial_body_is_rejected_when_total_read_deadline_expires(self):
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        cancelled = asyncio.Event()

        async def chunks():
            try:
                yield b"synthetic-private-canary"
                await asyncio.sleep(0.1)
                yield b"unread"
            finally:
                cancelled.set()

        with (patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 0.02),
              self.assertRaises(TimeoutError) as error):
            await read_active_body(chunks(), latch, latch.ticket())
        await asyncio.wait_for(cancelled.wait(), 1)
        self.assertNotIn("synthetic-private-canary", repr(error.exception))

    async def test_cancellation_resistant_stream_cannot_return_expired_body(self):
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))

        async def chunks():
            yield b"synthetic"
            try:
                await asyncio.sleep(0.1)
            except asyncio.CancelledError:
                yield b"-expired"

        with (patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 0.02),
              self.assertRaises(TimeoutError)):
            await read_active_body(chunks(), latch, latch.ticket())

    async def test_stream_timeout_error_is_not_mistaken_for_our_deadline(self):
        from personalcontext.ingest.transport.stream import BodyReadTimeout

        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))

        async def chunks():
            yield b"synthetic"
            raise TimeoutError("synthetic stream error")

        with self.assertRaises(TimeoutError) as error:
            await read_active_body(chunks(), latch, latch.ticket())
        self.assertNotIsInstance(error.exception, BodyReadTimeout)

    async def test_deadline_is_enforced_even_if_timer_cannot_run_first(self):
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))

        async def chunks():
            yield b"synthetic"

        with (patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 0),
              self.assertRaises(TimeoutError)):
            await read_active_body(chunks(), latch, latch.ticket())
