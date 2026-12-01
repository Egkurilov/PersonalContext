"""A killed reconciliation leaves the SQLite event and outbox atomic."""

import asyncio
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import append_identity, initialize_store

_CHILD = """
import os, sqlite3, sys
from pathlib import Path
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
db = sqlite3.connect(sys.argv[1])
db.execute('PRAGMA foreign_keys=ON')
db.set_trace_callback(lambda sql: os._exit(23) if sql.startswith('DELETE FROM jobs') else None)
reconcile_ledger(db, root=Path(sys.argv[2]))
"""


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class DeletionReconcileCrashTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit

    async def test_exit_between_event_and_job_delete_rolls_back(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            append_identity(root, self.event["event_id"], self.event["source_id"], self.event["source_event_key"])
            await self.writer.close()
            child = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", _CHILD, str(self.path), str(root)],
                                            capture_output=True, timeout=15, check=False)
            self.assertEqual(child.returncode, 23)
            with closing(sqlite3.connect(self.path)) as connection:
                connection.execute("PRAGMA foreign_keys=ON")
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
                self.assertEqual(reconcile_ledger(connection, root=root), 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
