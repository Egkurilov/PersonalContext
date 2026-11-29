"""Native pairing requires the owner password and cleans up its session."""

import asyncio
import secrets
import tempfile
import threading
import time
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

from personalcontext.auth.bootstrap_store import consume_bootstrap, issue_bootstrap
from personalcontext.auth.owner_login import OwnerLogin
from personalcontext.auth.password_executor import PasswordExecutor
from personalcontext.auth.password_hash import hash_password
from personalcontext.devices.native_pairing import issue_local_pairing
from personalcontext.devices.pairing import enroll
from personalcontext.jobs.writer import Writer
from personalcontext.storage.initialize import initialize_database


class NativePairingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        path = Path(self.directory.name) / "context.db"
        initialize_database(path)
        self.writer = Writer(path)
        await self.writer.start()
        self.executor = PasswordExecutor()
        self.login = await OwnerLogin.create(self.writer, self.executor)
        self.password = secrets.token_urlsafe(24)
        now = int(time.time()) - 2
        code = await self.writer.submit(partial(issue_bootstrap, now=now))
        self.assertTrue(await self.writer.submit(partial(consume_bootstrap, candidate=code,
                                                         encoded=hash_password(self.password), now=now + 1)))

    async def asyncTearDown(self):
        await self.executor.close()
        await self.writer.close()
        self.directory.cleanup()

    async def counts(self):
        return await self.writer.submit(lambda c: (c.execute("SELECT count(*) FROM owner_sessions").fetchone()[0],
                                                    c.execute("SELECT count(*) FROM pairing_codes").fetchone()[0]))

    async def test_password_authorized_single_use_extension_code_and_session_cleanup(self):
        origin = "chrome-extension://" + "a" * 32
        result = await issue_local_pairing(self.login, self.writer, self.password, 6, origin)
        self.assertEqual(result.status, "ok")
        self.assertIsNotNone(result.code)
        self.assertNotIn(result.code, repr(result))
        self.assertEqual(await self.counts(), (0, 1))
        now = int(time.time())
        self.assertIsNone(await self.writer.submit(partial(enroll, code=result.code, now=now)))
        self.assertIsNotNone(await self.writer.submit(partial(enroll, code=result.code, now=now, origin=origin)))
        self.assertIsNone(await self.writer.submit(partial(enroll, code=result.code, now=now, origin=origin)))
        self.assertEqual(await self.counts(), (0, 0))

    async def test_wrong_password_invalid_scope_and_origin_issue_no_code(self):
        for password, mask, origin in (("wrong-synthetic", 6, None), (self.password, 0, None),
                                       (self.password, 6, "https://example.test")):
            result = await issue_local_pairing(self.login, self.writer, password, mask, origin)
            self.assertNotEqual(result.status, "ok")
            self.assertIsNone(result.code)
        self.assertEqual(await self.counts(), (0, 0))

    async def test_issue_failure_revokes_native_owner_session(self):
        with patch("personalcontext.devices.native_pairing.issue_pairing", side_effect=RuntimeError("synthetic-detail")):
            result = await issue_local_pairing(self.login, self.writer, self.password, 6, None)
        self.assertEqual(result.status, "unavailable")
        self.assertNotIn("synthetic-detail", repr(result))
        self.assertEqual(await self.counts(), (0, 0))

    async def test_logout_failure_discards_undisclosed_code_and_session(self):
        with patch.object(self.login, "logout", return_value=False):
            result = await issue_local_pairing(self.login, self.writer, self.password, 6, None)
        self.assertEqual(result.status, "unavailable")
        self.assertIsNone(result.code)
        self.assertEqual(await self.counts(), (0, 0))

    async def test_cancel_during_issue_discards_code_and_session_after_commit(self):
        from personalcontext.devices.pairing import issue_pairing

        entered, release = threading.Event(), threading.Event()

        def delayed(*args, **kwargs):
            entered.set()
            release.wait(5)
            return issue_pairing(*args, **kwargs)

        with patch("personalcontext.devices.native_pairing.issue_pairing", side_effect=delayed):
            task = asyncio.create_task(issue_local_pairing(self.login, self.writer, self.password, 6, None))
            self.assertTrue(await asyncio.to_thread(entered.wait, 5))
            task.cancel()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(await self.counts(), (0, 0))
