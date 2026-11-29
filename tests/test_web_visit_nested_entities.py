"""Synthetic metadata with nested entities must not reach the ledger or outbox."""

import unittest
from urllib.parse import quote

import test_web_visit_guards as fixture
from test_web_visit_ledger import synthetic_event


class WebVisitNestedEntityTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixture.WebVisitGuardTests.asyncSetUp
    asyncTearDown = fixture.WebVisitGuardTests.asyncTearDown
    prepare = fixture.WebVisitGuardTests.prepare
    submit = fixture.WebVisitGuardTests.submit
    counts = fixture.WebVisitGuardTests.counts

    async def test_nested_path_and_title_are_rejected_before_persistence(self):
        await self.prepare()
        event = synthetic_event(self.devices[0].device_id, self.source)
        title = "&#112;assword: synthetic"
        for _ in range(5):
            title = title.replace("&", "&amp;")
        payloads = (event["payload"] | {"url": "https://example.org" + quote("/&#38;#108;ogin", safe="/")},
                    event["payload"] | {"title": title})
        for payload in payloads:
            with self.subTest(kind="url" if "ogin" in payload["url"] else "title"):
                self.event = event | {"payload": payload}
                self.assertEqual(await self.submit(), "rejected")
                self.assertEqual(await self.counts(), (0, 0))
        self.event = event
        self.assertEqual(await self.submit(), "accepted")
        self.assertEqual(await self.counts(), (1, 1))
