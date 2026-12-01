"""Disabled ingestion must not receive the request body."""

import unittest
from pathlib import Path

from starlette.requests import Request

from personalcontext.app import create_app
from personalcontext.ingest.transport.http import ingest_batch
from personalcontext.ingest.transport.stream import CapturePaused, read_active_body
from personalcontext.privacy.runtime.latch import CaptureLatch


class IngestNoReadTests(unittest.IsolatedAsyncioTestCase):
    async def test_pause_and_resume_interrupts_original_stream(self):
        latch = CaptureLatch()
        self.assertTrue(latch.resume_if_unchanged(latch.generation()))
        ticket = latch.ticket()

        async def source():
            yield b"["
            latch.pause()
            self.assertTrue(latch.drain())
            self.assertTrue(latch.resume_if_unchanged(latch.generation()))
            yield b"]"

        with self.assertRaises(CapturePaused):
            await read_active_body(source(), latch, ticket)

    async def test_disabled_route_does_not_consume_body(self):
        consumed = []

        async def receive():
            consumed.append(True)
            raise AssertionError("Body must not be read")

        app = create_app(Path("synthetic-unused.db"))
        scope = {"type": "http", "method": "POST", "path": "/api/v1/ingest/batch", "app": app,
                 "headers": [(b"authorization", b"Bearer synthetic"), (b"x-device-id", b"synthetic")]}
        response = await ingest_batch(Request(scope, receive))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(consumed, [])
