"""Synthetic Node deletion client against a real isolated loopback server."""

import json
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

import test_ingest_transport_race as fixture
import uvicorn

from personalcontext.app import create_app


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class EventDeleteClientLiveTests(unittest.TestCase):
    def test_synthetic_client_confirms_real_server_deletion(self):
        sample = fixture.IngestTransportRaceTests(methodName="test_pause_and_resume_before_writer_cannot_revive_batch")
        sample.setUp()
        closed = False
        server = thread = listener = None
        try:
            device, _source, event = sample.prepare_event()
            self.assertEqual(sample.post(device, [event]).json()["results"], ["accepted"])
            root = sample.client.app.state.deletion_root
            database = Path(sample.directory.name) / "context.db"
            session = sample.client.cookies.get("pc_session")
            sample.client.__exit__(None, None, None)
            closed = True
            app = create_app(database, deletion_root=root)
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
            process = subprocess.run(["node", "tests/support_event_delete_client.mjs"],
                input=json.dumps({"port": port, "session": session, "eventId": event["event_id"]}),
                capture_output=True, text=True, timeout=30, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(process.stdout, "Synthetic deletion client passed\n")
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT count(*) FROM security_audit WHERE event_type='event_delete'").fetchone()[0], 1)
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
            if hasattr(sample, "journal_directory"):
                sample.journal_directory.cleanup()
