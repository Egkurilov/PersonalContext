"""Exercise the default ingest admission limit with independent local sockets."""

import http.client
import socket
import threading
import time
from contextlib import ExitStack
from unittest.mock import patch

import httpx

from personalcontext.ingest.transport import http as ingest_http


def check_default_capacity(test, port, headers, device, app):
    entered, all_reading = [], threading.Event()
    original = ingest_http.read_active_body

    async def observe(*args, **kwargs):
        entered.append(True)
        if len(entered) == 16:
            all_reading.set()
        return await original(*args, **kwargs)

    with (patch.object(ingest_http, "read_active_body", observe),
          patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 60), ExitStack() as stack):
        for _ in range(16):
            connection = stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout=10))
            connection.sendall(headers + b"[")
        test.assertTrue(all_reading.wait(25), "Synthetic requests did not reach body reading")
        with socket.create_connection(("127.0.0.1", port), timeout=10) as extra:
            extra.sendall(headers)
            response = http.client.HTTPResponse(extra)
            response.begin()
            body = response.read()
            test.assertEqual(response.status, 503)
            test.assertEqual(response.getheader("Retry-After"), "1")
            test.assertEqual(response.getheader("Cache-Control"), "no-store")
            test.assertEqual(body, b'{"error":"ingest_overloaded"}')
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with app.state.ingest_admission._cond:
            if app.state.ingest_admission._value == 16:
                break
        threading.Event().wait(0.02)
    else:
        test.fail("Ingest slots were not released after disconnect")
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Host": "127.0.0.1:17890"},
                      trust_env=False, timeout=10) as client:
        response = client.post("/api/v1/ingest/batch", content=b"{", headers=device | {"Content-Type": "application/json"})
        test.assertEqual(response.status_code, 400)
