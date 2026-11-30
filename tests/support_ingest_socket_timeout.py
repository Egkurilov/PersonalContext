"""Send an incomplete synthetic body over a real local TCP connection."""

import http.client
import socket
import sqlite3
from contextlib import closing
from unittest.mock import patch

from support_ingest_socket_capacity import check_default_capacity


def check_slow_body(test, port, path, device, classified, app):
    headers = (
        "POST /api/v1/ingest/batch HTTP/1.1\r\n"
        "Host: 127.0.0.1:17890\r\n"
        "Content-Type: application/json\r\n"
        "Content-Length: 100\r\n"
        f"Authorization: Bearer {device['Authorization'][7:]}\r\n"
        f"X-Device-Id: {device['X-Device-Id']}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    with (patch("personalcontext.ingest.transport.stream._BODY_TIMEOUT", 0.2),
          socket.create_connection(("127.0.0.1", port), timeout=5) as connection):
        connection.sendall(headers + b"synthetic-private-canary")
        response = http.client.HTTPResponse(connection)
        response.begin()
        body = response.read()
        test.assertEqual(response.status, 408)
        test.assertEqual(response.getheader("Cache-Control"), "no-store")
        test.assertNotIn(b"synthetic-private-canary", body)
        test.assertEqual(body, b'{"error":"request_timeout"}')
    check_default_capacity(test, port, headers, device, app)
    test.assertEqual(classified, [])
    with closing(sqlite3.connect(path)) as connection:
        test.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
        test.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
