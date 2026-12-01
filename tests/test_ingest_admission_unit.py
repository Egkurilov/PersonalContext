"""Admission returns capacity after every handler exit."""

import asyncio
import threading
import unittest
from types import SimpleNamespace

from fastapi.responses import Response

from personalcontext.ingest.transport.admission import admit


class AdmissionUnitTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_request_still_releases_slot(self):
        slots = threading.BoundedSemaphore(1)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(ingest_admission=slots)))

        async def handler(_request):
            self.fail("invalid request was admitted")

        with self.assertRaises(AttributeError):
            await admit(request, handler)
        self.assertTrue(slots.acquire(blocking=False))
        slots.release()

    async def test_success_and_failure_release_the_single_slot(self):
        slots = threading.BoundedSemaphore(1)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(ingest_admission=slots)), scope={})

        async def handler(_request):
            return Response(status_code=204)

        async def fail(_request):
            raise RuntimeError("synthetic")

        self.assertEqual((await admit(request, handler)).status_code, 204)
        with self.assertRaises(RuntimeError):
            await admit(request, fail)
        self.assertTrue(slots.acquire(blocking=False))
        slots.release()

    async def test_cancelled_handler_releases_its_slot(self):
        slots = threading.BoundedSemaphore(1)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(ingest_admission=slots)), scope={})
        entered = asyncio.Event()

        async def handler(_request):
            entered.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(admit(request, handler))
        await asyncio.wait_for(entered.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(slots.acquire(blocking=False))
        slots.release()
