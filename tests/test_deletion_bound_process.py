"""A new application process reconciles a bound synthetic profile before readiness."""

import asyncio
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from functools import partial
from pathlib import Path

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import append_identity, initialize_store

_CHILD = """
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from personalcontext.app import create_app
with TestClient(create_app(Path(sys.argv[1]), deletion_root=Path(sys.argv[2])),
                base_url='http://127.0.0.1:17890', client=('127.0.0.1', 1000)) as client:
    print(client.get('/readyz').status_code, flush=True)
"""


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class BoundJournalProcessTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit

    async def test_new_process_reconciles_before_ready(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            binding = partial(bind_journal, root=root, token=self.owner.token, csrf=self.owner.csrf, now=1011)
            self.assertTrue(await self.writer.submit(binding))
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            append_identity(root, self.event["event_id"], self.event["source_id"], self.event["source_event_key"])
            await self.writer.close()
            child = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", _CHILD, str(self.path), str(root)],
                                             capture_output=True, timeout=20, check=False)
            self.assertEqual((child.returncode, child.stdout.strip()), (0, b"200"))
            with closing(sqlite3.connect(self.path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
