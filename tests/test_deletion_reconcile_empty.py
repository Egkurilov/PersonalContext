"""An empty authenticated journal still requires valid ledger identities."""

import os
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.deletion import reconcile as reconcile_module
from personalcontext.ingest.deletion.reconcile import reconcile_ledger
from personalcontext.ingest.deletion.store import initialize_store


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class EmptyJournalReconcileTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_empty_journal_validates_identity_without_computing_marker_macs(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)
            with (patch("personalcontext.ingest.deletion.reconcile._identity_macs", side_effect=AssertionError("unexpected")),
                  patch.object(reconcile_module, "validate_empty_ledger", wraps=reconcile_module.validate_empty_ledger) as check):
                self.assertEqual(await self.writer.submit(partial(reconcile_ledger, root=root)), 0)
                self.assertEqual(check.call_count, 1)
            self.assertEqual(await self.counts(), (1, 1))
            await self.writer.submit(lambda connection: connection.execute("UPDATE events SET source_event_key='bad/key'"))
            with self.assertRaises(ValueError):
                await self.writer.submit(partial(reconcile_ledger, root=root))
            self.assertEqual(await self.counts(), (1, 1))

    async def test_unusual_sqlite_text_types_keep_full_marker_path(self):
        from test_tls_file_acl import protect_fixture

        class DerivedText(str):
            pass

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)

            def reconcile_with_subclasses(connection):
                original = connection.text_factory
                connection.text_factory = lambda value: DerivedText(value.decode("utf-8"))
                try:
                    return reconcile_ledger(connection, root=root)
                finally:
                    connection.text_factory = original

            with patch.object(reconcile_module, "_identity_macs", wraps=reconcile_module._identity_macs) as check:
                self.assertEqual(await self.writer.submit(reconcile_with_subclasses), 0)
                self.assertEqual(check.call_count, 1)

    async def test_custom_row_factory_keeps_the_join_path(self):
        from test_tls_file_acl import protect_fixture

        await self.prepare()
        self.event = synthetic_event(self.devices[0].device_id, self.source)
        self.assertEqual(await self.submit(), "accepted")
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            parent, root = Path(directory), Path(directory) / "journal"
            root.mkdir()
            protect_fixture(parent, root)
            initialize_store(root)

            def reconcile_with_rows(connection):
                original = connection.row_factory
                connection.row_factory = lambda _cursor, row: tuple(row)
                try:
                    return reconcile_ledger(connection, root=root)
                finally:
                    connection.row_factory = original

            with patch.object(reconcile_module, "validate_empty_ledger", side_effect=AssertionError("unexpected")):
                self.assertEqual(await self.writer.submit(reconcile_with_rows), 0)
