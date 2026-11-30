"""Synthetic concurrent requests cannot exceed the ingest admission bound."""

import asyncio
import sys
import threading
import unittest

import httpx
import test_ingest_transport_race as fixture
from test_sources_http import ORIGIN


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestAdmissionTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    prepare_event = fixture.IngestTransportRaceTests.prepare_event
    assert_empty = fixture.IngestTransportRaceTests.assert_empty

    def test_saturation_rejects_before_body_and_cancel_releases_capacity(self):
        device, _source, _event = self.prepare_event()
        app = self.client.app
        app.state.ingest_admission = threading.BoundedSemaphore(1)

        async def exercise():
            started, stopped = asyncio.Event(), asyncio.Event()
            read_extra = []

            async def first_body():
                try:
                    started.set()
                    yield b"synthetic"
                    await asyncio.Event().wait()
                finally:
                    stopped.set()

            async def extra_body():
                read_extra.append(True)
                yield b"synthetic-private-canary"

            transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1000))
            async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
                headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"],
                           "Content-Type": "application/json"}
                first = asyncio.create_task(client.post("/api/v1/ingest/batch", content=first_body(), headers=headers))
                try:
                    await asyncio.wait_for(started.wait(), 3)
                    excess = await client.post("/api/v1/ingest/batch", content=extra_body(), headers=headers)
                    self.assertEqual(excess.status_code, 503)
                    self.assertEqual(excess.json(), {"error": "ingest_overloaded"})
                    self.assertEqual(excess.headers["retry-after"], "1")
                    self.assertEqual(excess.headers["cache-control"], "no-store")
                    self.assertEqual(read_extra, [])
                finally:
                    first.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await first
                self.assertTrue(stopped.is_set())
                retry = await client.post("/api/v1/ingest/batch", content=b"invalid", headers=headers)
                self.assertEqual(retry.status_code, 400)

        self.client.portal.call(exercise)
        self.assert_empty()
