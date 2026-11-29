"""The future ingestion transport must bound untrusted streamed bodies."""

import traceback
import unittest

from starlette.requests import ClientDisconnect, Request

from personalcontext.ingest.transport.body import BodyLimitExceeded, read_bounded_body


class IngestStreamBodyTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_limit_and_multiple_chunks(self):
        async def chunks():
            yield b"a" * (512 * 1024)
            yield b"b" * (512 * 1024)

        body = await read_bounded_body(chunks())
        self.assertEqual(len(body), 1024 * 1024)
        self.assertEqual(body[:1], b"a")
        self.assertEqual(body[-1:], b"b")

    async def test_limit_rejects_without_reading_further_or_retaining_body(self):
        canary = b"syntheticSensitiveBody9283"
        read_after_limit = False

        async def chunks():
            nonlocal read_after_limit
            yield canary
            yield b"x" * (1024 * 1024)
            read_after_limit = True
            yield b"unused"

        try:
            await read_bounded_body(chunks())
            self.fail("Oversized body accepted")
        except BodyLimitExceeded as error:
            self.assertFalse(read_after_limit)
            self.assertNotIn(canary.decode(), "".join(traceback.format_exception(error)))
            for frame, _ in traceback.walk_tb(error.__traceback__):
                if frame.f_globals.get("__name__") == "personalcontext.ingest.transport.body":
                    self.assertNotIn(canary.decode(), repr(frame.f_locals))

    async def test_disconnect_is_not_a_successful_partial_body(self):
        async def chunks():
            yield b"partial"
            raise ConnectionError("disconnected")

        with self.assertRaises(ConnectionError):
            await read_bounded_body(chunks())

    async def test_asgi_request_ignores_false_length_and_stops_reading(self):
        messages = [
            {"type": "http.request", "body": b"a" * (1024 * 1024), "more_body": True},
            {"type": "http.request", "body": b"b", "more_body": True},
            {"type": "http.request", "body": b"unread", "more_body": False},
        ]

        async def receive():
            return messages.pop(0)

        request = Request({"type": "http", "headers": [(b"content-length", b"1")]}, receive)
        with self.assertRaises(BodyLimitExceeded):
            await read_bounded_body(request.stream())
        self.assertEqual(len(messages), 1)

    async def test_asgi_disconnect_is_not_partial_success(self):
        messages = [
            {"type": "http.request", "body": b"partial", "more_body": True},
            {"type": "http.disconnect"},
        ]

        async def receive():
            return messages.pop(0)

        request = Request({"type": "http", "headers": []}, receive)
        with self.assertRaises(ClientDisconnect):
            await read_bounded_body(request.stream())
