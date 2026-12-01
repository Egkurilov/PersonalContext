"""Synthetic owner client against a real isolated loopback source app."""

import json
import os
import socket
import sqlite3
import subprocess
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

import test_sources_http as fixture
import uvicorn

from personalcontext.app import create_app


class OwnerAccessClientLiveTests(unittest.TestCase):
    def test_synthetic_login_session_and_logout(self):
        sample = fixture.SourcesHttpTests(methodName="test_device_sees_only_own_unverified_source_and_no_capture_grants")
        sample.setUp()
        closed = False
        server = thread = listener = None
        try:
            database = Path(sample.directory.name) / "context.db"
            sample.client.__exit__(None, None, None)
            closed = True
            with closing(sqlite3.connect(database)) as connection:
                previous = connection.execute("SELECT count(*) FROM owner_sessions").fetchone()[0]
            app = create_app(database)
            server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False, proxy_headers=False, ws="none"))
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.bind(("127.0.0.1", 0))
            listener.listen(32)
            port = listener.getsockname()[1]
            thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            deadline = time.monotonic() + 20
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(server.started, "Synthetic server did not start")
            process = subprocess.run(["node", "tests/support_owner_access_client.mjs"],
                input=json.dumps({"port": port, "password": fixture.CANDIDATE}), capture_output=True, text=True,
                timeout=30, check=False, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(process.stdout, "Synthetic owner client passed\n")
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM owner_sessions").fetchone()[0], previous)
                self.assertGreaterEqual(connection.execute("SELECT count(*) FROM security_audit WHERE event_type='owner_logout'").fetchone()[0], 1)
        finally:
            if server is not None:
                server.should_exit = True
            if thread is not None:
                thread.join(timeout=20)
                self.assertFalse(thread.is_alive(), "Synthetic server did not stop")
            if listener is not None:
                listener.close()
            if not closed:
                sample.client.__exit__(None, None, None)
            sample.directory.cleanup()
