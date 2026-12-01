"""Owner-authorized recovery never moves the retention watermark backwards."""

import os
import sqlite3
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

import test_deletion_expire_batch as fixture

from personalcontext.ingest.deletion.clock_recovery.latch import reserve
from personalcontext.ingest.deletion.clock_recovery.service import recover_clock


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class RetentionClockRecoveryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.ExpireBatchTests.asyncSetUp
    asyncTearDown = fixture.ExpireBatchTests.asyncTearDown
    prepare = fixture.ExpireBatchTests.prepare
    submit = fixture.ExpireBatchTests.submit
    counts = fixture.ExpireBatchTests.counts
    setup_journal_and_events = fixture.ExpireBatchTests.setup_journal_and_events

    async def setup_clock(self, root):
        await self.setup_journal_and_events(root)
        values = [("retention.clock.v1", "2000"), ("retention.anchor.wall.v1", "1900"),
                  ("retention.anchor.monotonic.v1", "100"), ("retention.monotonic.v1", "200")]
        await self.writer.submit(lambda db: db.executemany("INSERT INTO app_metadata(key,value) VALUES (?,?)", values))
        self.latch.pause()
        self.reservation = reserve(self.latch)
        self.assertIsNotNone(self.reservation)
        self.assertTrue(self.latch.drain())

    async def recover(self, root, *, token=None, csrf=None, wall=2010, mono=5):
        return await self.writer.submit(partial(recover_clock, root=root, latch=self.latch, reservation=self.reservation,
            token=self.owner.token if token is None else token, csrf=self.owner.csrf if csrf is None else csrf,
            clock=lambda: wall, monotonic=lambda: mono))

    async def read_clock(self):
        return dict(await self.writer.submit(lambda db: db.execute(
            "SELECT key,value FROM app_metadata WHERE key LIKE 'retention.%'").fetchall()))

    async def test_owner_reanchors_without_deleting_or_resuming_capture(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "deletion"
            await self.setup_clock(root)
            self.assertEqual(await self.recover(root), "ok")
            state = await self.read_clock()
            self.assertEqual((state["retention.clock.v1"], state["retention.anchor.wall.v1"]), ("2010", "2010"))
            self.assertEqual((state["retention.anchor.monotonic.v1"], state["retention.monotonic.v1"]), ("5", "5"))
            self.assertTrue(self.latch.is_paused())
            self.assertEqual(await self.counts(), (2, 2))
            count = await self.writer.submit(lambda db: db.execute(
                "SELECT count(*) FROM security_audit WHERE event_type='deletion_recovery' AND actor='owner'").fetchone()[0])
            self.assertEqual(count, 1)

    async def test_bad_owner_or_backwards_clock_never_changes_state(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "deletion"
            await self.setup_clock(root)
            original = await self.read_clock()
            for arguments in ({"csrf": "synthetic-invalid"}, {"wall": 1999}):
                with self.subTest(arguments=arguments):
                    self.assertNotEqual(await self.recover(root, **arguments), "ok")
                    self.assertEqual(await self.read_clock(), original)
                    self.assertEqual(await self.counts(), (2, 2))

    async def test_forward_jump_during_recovery_does_not_change_watermark(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "deletion"
            await self.setup_clock(root)
            original = await self.read_clock()
            times = iter((2010, 2020))
            result = await self.writer.submit(partial(recover_clock, root=root, latch=self.latch, reservation=self.reservation,
                token=self.owner.token, csrf=self.owner.csrf, clock=lambda: next(times), monotonic=lambda: 5))
            self.assertEqual(result, "conflict")
            self.assertEqual(await self.read_clock(), original)

    async def test_trigger_cannot_delete_events_during_recovery(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "deletion"
            await self.setup_clock(root)
            original = await self.read_clock()
            await self.writer.submit(lambda db: db.execute("CREATE TRIGGER synthetic_clock_attack AFTER UPDATE ON app_metadata "
                                                           "BEGIN DELETE FROM events; END"))
            with self.assertRaises(sqlite3.DatabaseError):
                await self.recover(root)
            self.assertEqual(await self.read_clock(), original)
            self.assertEqual(await self.counts(), (2, 2))

    async def test_pending_recovery_blocks_resume_and_invalid_anchor_is_rejected(self):
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "deletion"
            await self.setup_clock(root)
            self.assertFalse(self.latch.resume_if_unchanged(self.latch.generation()))
            original = await self.read_clock()
            self.assertEqual(await self.recover(root, wall=1999), "conflict")
            self.assertEqual(await self.read_clock(), original)
            await self.writer.submit(lambda db: db.execute(
                "UPDATE app_metadata SET value='invalid' WHERE key='retention.monotonic.v1'"))
            with self.assertRaises(ValueError):
                await self.recover(root)
            self.assertEqual(await self.counts(), (2, 2))
