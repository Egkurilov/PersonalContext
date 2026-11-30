"""An interrupted synthetic deletion is reconciled before application readiness."""

import asyncio
import json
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
from fastapi.testclient import TestClient
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.store import initialize_store

_CHILD = """
import json,os,sqlite3,sys
from pathlib import Path
from unittest.mock import patch
from personalcontext.ingest.deletion.delete_one import delete_one
from personalcontext.privacy.runtime.latch import CaptureLatch
data=json.load(sys.stdin)
db=sqlite3.connect(data['database'])
db.execute('PRAGMA foreign_keys=ON')
db.execute('PRAGMA synchronous=FULL')
with patch('personalcontext.ingest.deletion.delete_one._reconcile_locked', side_effect=lambda *a,**k: os._exit(23)):
    delete_one(db,root=Path(data['root']),latch=CaptureLatch(),token=data['token'],csrf=data['csrf'],
               event_id=data['event_id'],now=1017, clock=lambda: 1017)
"""


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeleteOneCrashTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit

    async def test_exit_after_marker_reconciles_before_ready(self):
        from test_tls_file_acl import protect_fixture

        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            self.assertTrue(await self.writer.submit(partial(bind_journal, root=root, token=self.owner.token,
                                                             csrf=self.owner.csrf, now=1011)))
            await self.prepare()
            self.event = synthetic_event(self.devices[0].device_id, self.source)
            self.assertEqual(await self.submit(), "accepted")
            await self.writer.close()
            data = json.dumps({"database": str(self.path), "root": str(root), "token": self.owner.token,
                               "csrf": self.owner.csrf, "event_id": self.event["event_id"]})
            child = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", _CHILD], input=data,
                                             text=True, capture_output=True, timeout=20, check=False)
            self.assertEqual(child.returncode, 23)
            with closing(sqlite3.connect(self.path)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)

            def restart():
                with TestClient(create_app(self.path, deletion_root=root), base_url="http://127.0.0.1:17890",
                                client=("127.0.0.1", 1000)) as client:
                    self.assertEqual(client.get("/readyz").status_code, 200)
                    self.assertTrue(client.app.state.capture_latch.is_paused())
                    with closing(sqlite3.connect(self.path)) as connection:
                        self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                        self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
                        audit = connection.execute("SELECT event_type,actor,status FROM security_audit "
                                                   "WHERE event_type='deletion_recovery'").fetchall()
                        self.assertEqual(audit, [("deletion_recovery", "system", "success")])

            await asyncio.to_thread(restart)
