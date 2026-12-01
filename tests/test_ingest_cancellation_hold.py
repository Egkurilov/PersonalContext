"""Cancellation-resistant synthetic streams retain their admission slot."""

import asyncio
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from starlette.responses import Response

from personalcontext.ingest.transport.admission import admit
from personalcontext.ingest.transport.stream import BodyReadTimeout, read_active_body
from personalcontext.privacy.runtime.latch import CaptureLatch


class IngestCancellationHoldTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_returns_but_slot_is_held_until_stream_stops(self):
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            ingest_admission=threading.BoundedSemaphore(1))), scope={})
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        entered, release, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def chunks():
            try:
                yield b"synthetic"
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    await release.wait()
                    yield b"late"
            finally:
                stopped.set()

        async def process(req):
            try:
                await read_active_body(chunks(), latch, latch.ticket(), on_detached=req.scope["personalcontext.ingest_detach"])
            except BodyReadTimeout:
                return Response(status_code=408)
            return Response(status_code=200)

        async def fail_if_admitted(_req):
            self.fail("second request entered while prior stream was still running")

        with patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 0.02):
            first = asyncio.create_task(admit(request, process))
            try:
                await asyncio.wait_for(entered.wait(), 1)
                done, _ = await asyncio.wait({first}, timeout=1)
                self.assertIn(first, done, "timeout waited for a cancellation-resistant stream")
                self.assertEqual(first.result().status_code, 408)
                self.assertFalse(stopped.is_set())
                self.assertEqual((await admit(request, fail_if_admitted)).status_code, 503)
            finally:
                release.set()
                await asyncio.wait_for(stopped.wait(), 1)
                await asyncio.sleep(0)
                if not first.done():
                    await asyncio.wait_for(first, 1)

        async def success(_req):
            return Response(status_code=204)

        self.assertEqual((await admit(request, success)).status_code, 204)

    async def test_cancelled_caller_retains_slot_until_stream_stops(self):
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            ingest_admission=threading.BoundedSemaphore(1))), scope={})
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        entered, release, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def chunks():
            try:
                entered.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    await release.wait()
                    yield b"late"
            finally:
                stopped.set()

        async def process(req):
            await read_active_body(chunks(), latch, latch.ticket(), on_detached=req.scope["personalcontext.ingest_detach"])
            return Response(status_code=200)

        first = asyncio.create_task(admit(request, process))
        try:
            await asyncio.wait_for(entered.wait(), 1)
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            self.assertFalse(stopped.is_set())
            self.assertEqual((await admit(request, process)).status_code, 503)
        finally:
            release.set()
            await asyncio.wait_for(stopped.wait(), 1)
            await asyncio.sleep(0)
