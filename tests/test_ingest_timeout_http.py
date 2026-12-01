"""An incomplete synthetic HTTP request expires before classification or commit."""

import asyncio
import sys
import unittest
from unittest.mock import patch

import httpx
import test_ingest_transport_race as fixture
from test_sources_http import ORIGIN


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestTimeoutHttpTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    prepare_event = fixture.IngestTransportRaceTests.prepare_event
    assert_empty = fixture.IngestTransportRaceTests.assert_empty

    def test_slow_stream_returns_no_store_408_without_classifying_or_committing(self):
        device, _source, _event = self.prepare_event()
        app, called = self.client.app, []
        app.state.ingest_classifier = lambda *_args: called.append(True)
        started, closed = [], asyncio.Event()

        async def chunks():
            try:
                started.append(True)
                yield b"synthetic-private-canary"
                await asyncio.sleep(1)
                yield b"unread"
            finally:
                closed.set()

        async def request():
            transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1000))
            async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
                result = await client.post("/api/v1/ingest/batch", content=chunks(), headers={
                    "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"],
                    "Content-Type": "application/json"})
                await asyncio.wait_for(closed.wait(), 3)
                return result

        with patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 0.25):
            response = self.client.portal.call(request)
        self.assertEqual(response.status_code, 408)
        self.assertEqual(response.json(), {"error": "request_timeout"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn("synthetic-private-canary", response.text)
        self.assertEqual(called, [])
        self.assertEqual(started, [True])
        self.assertTrue(closed.is_set())
        self.assert_empty()
