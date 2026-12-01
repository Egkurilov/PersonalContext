"""Cancellation must not leave usable native credentials behind when storage works."""

import asyncio
import unittest
from unittest.mock import patch

import test_native_pairing as fixture

from personalcontext.devices.native_pairing import issue_local_pairing


class NativePairingCancellationTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.NativePairingTests.asyncSetUp
    asyncTearDown = fixture.NativePairingTests.asyncTearDown
    counts = fixture.NativePairingTests.counts

    async def test_cancel_after_authentication_discards_session(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.login.authenticate

        async def delayed(password):
            result = await original(password)
            entered.set()
            await release.wait()
            return result

        with patch.object(self.login, "authenticate", side_effect=delayed):
            task = asyncio.create_task(issue_local_pairing(self.login, self.writer, self.password, 6))
            await asyncio.wait_for(entered.wait(), 5)
            task.cancel()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(await self.counts(), (0, 0))

    async def test_cancel_during_logout_discards_undisclosed_code(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.login.logout

        async def delayed(token, csrf):
            entered.set()
            await release.wait()
            return await original(token, csrf)

        with patch.object(self.login, "logout", side_effect=delayed):
            task = asyncio.create_task(issue_local_pairing(self.login, self.writer, self.password, 6))
            await asyncio.wait_for(entered.wait(), 5)
            task.cancel()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(await self.counts(), (0, 0))

    async def test_storage_failure_never_releases_code(self):
        with (patch.object(self.login, "logout", return_value=False),
              patch("personalcontext.devices.native_pairing.discard_native", side_effect=RuntimeError("synthetic detail"))):
            result = await issue_local_pairing(self.login, self.writer, self.password, 6)
        self.assertEqual(result.status, "unavailable")
        self.assertIsNone(result.code)
        self.assertNotIn("synthetic detail", repr(result))
