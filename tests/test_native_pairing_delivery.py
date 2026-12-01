"""A closed native dialog cannot leave a completed code undisclosed."""

import asyncio
import unittest
from unittest.mock import patch

import test_native_pairing as fixture

from personalcontext.devices.native_pairing import issue_local_pairing
from personalcontext.devices.native_pairing_delivery import PairingDelivery


class PairingDeliveryTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.NativePairingTests.asyncSetUp
    asyncTearDown = fixture.NativePairingTests.asyncTearDown
    counts = fixture.NativePairingTests.counts

    async def test_close_after_issue_before_display_discards_code(self):
        delivery = PairingDelivery(self.writer, asyncio.get_running_loop())
        result = await delivery.issue(self.login, self.password, 6, "chrome-extension://" + "a" * 32)
        self.assertEqual(result.status, "ok")
        self.assertEqual(await self.counts(), (0, 1))
        cleanup = delivery.close()
        self.assertIsNotNone(cleanup)
        await asyncio.wrap_future(cleanup)
        self.assertIsNone(delivery.take(result))
        self.assertEqual(await self.counts(), (0, 0))
        bindings = await self.writer.submit(lambda c: c.execute("SELECT count(*) FROM extension_pairings").fetchone()[0])
        self.assertEqual(bindings, 0)

    async def test_close_before_issue_finishes_discards_code(self):
        delivery = PairingDelivery(self.writer, asyncio.get_running_loop())
        delivery.close()
        result = await delivery.issue(self.login, self.password, 6, None)
        self.assertNotEqual(result.status, "ok")
        self.assertEqual(await self.counts(), (0, 0))

    async def test_close_while_result_is_in_flight_discards_committed_code(self):
        delivery = PairingDelivery(self.writer, asyncio.get_running_loop())
        ready, release = asyncio.Event(), asyncio.Event()

        async def delayed(*args):
            result = await issue_local_pairing(*args)
            ready.set()
            await release.wait()
            return result

        with patch("personalcontext.devices.native_pairing_delivery.issue_local_pairing", side_effect=delayed):
            task = asyncio.create_task(delivery.issue(self.login, self.password, 6, None))
            await asyncio.wait_for(ready.wait(), 5)
            self.assertEqual(await self.counts(), (0, 1))
            self.assertIsNone(delivery.close())
            release.set()
            self.assertNotEqual((await task).status, "ok")
        self.assertEqual(await self.counts(), (0, 0))

    async def test_displayed_code_is_not_discarded_when_dialog_closes(self):
        delivery = PairingDelivery(self.writer, asyncio.get_running_loop())
        result = await delivery.issue(self.login, self.password, 6, None)
        self.assertIs(delivery.take(result), result)
        self.assertIsNone(delivery.close())
        self.assertEqual(await self.counts(), (0, 1))
