"""A disconnected request cannot release a still-running deletion slot."""

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from starlette.datastructures import Headers, State

from personalcontext.ingest.deletion.confirm.http import delete


class RequestFixture:
    def __init__(self, app):
        self.app, self.scope, self.query_params, self.cookies = app, {}, {}, {}
        self.headers = Headers({"origin": "http://127.0.0.1:17890", "content-type": "application/json"})

    async def stream(self):
        yield json.dumps({"event_id": "11111111-1111-4111-8111-111111111111", "scope": "event",
                          "counts": {"events": 1, "contents": 0, "jobs": 1}, "confirm": True,
                          "confirmation_token": "c" * 43}).encode()


class DeleteFlightTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_request_keeps_single_flight_until_operation_finishes(self):
        app, started, release = SimpleNamespace(state=State()), asyncio.Event(), asyncio.Event()
        async def operation(*_args):
            started.set()
            await release.wait()
            return 204
        with patch("personalcontext.ingest.deletion.confirm.http._execute", side_effect=operation) as called:
            first = asyncio.create_task(delete(RequestFixture(app)))
            await asyncio.wait_for(started.wait(), 2)
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            second = await delete(RequestFixture(app))
            self.assertEqual(second.status_code, 409)
            self.assertEqual(called.call_count, 1)
            release.set()
            self.assertEqual(await asyncio.wait_for(app.state.deletion_flight, 2), 204)
