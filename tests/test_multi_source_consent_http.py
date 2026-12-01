"""Explicit multi-source policy remains paused and cannot start collection."""

import unittest

import test_sources_http as fixture


class MultiSourceConsentTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown
    create = fixture.SourcesHttpTests.create
    config = fixture.SourcesHttpTests.config

    def test_multiple_registered_sources_with_deny_remain_paused(self):
        first = self.create(self.devices[0]).json()["source_id"]
        second = self.create(self.devices[1], "windows").json()["source_id"]
        denied = self.create(self.devices[0]).json()["source_id"]
        prior = {"version": 1, "paused": True, "ttl": 600, "allowed": [], "denied": [denied], "grants": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=prior, headers=self.owner_headers).status_code, 200)
        draft = {"version": 2, "paused": True, "ttl": 86400, "allowed": [first, second], "denied": [denied],
                 "grants": [{"source": first, "scope": "metadata"}, {"source": first, "scope": "text"},
                            {"source": second, "scope": "metadata"}]}
        response = self.client.patch("/api/v1/privacy/policy/registered", json=draft, headers=self.owner_headers)
        self.assertEqual(response.status_code, 200)
        saved = self.client.get("/api/v1/privacy/policy").json()
        self.assertTrue(saved["effective_paused"])
        self.assertEqual(set(saved["allowed"]), {first, second})
        self.assertEqual(saved["denied"], [denied])
        self.assertEqual({(item["source"], item["scope"]) for item in saved["grants"]},
                         {(first, "metadata"), (first, "text"), (second, "metadata")})
        for device in self.devices:
            config = self.config(device).json()
            self.assertTrue(config["paused"])
            self.assertFalse(config["collection_enabled"])
            self.assertTrue(all(source["paused"] and not source["scopes"] for source in config["sources"]))
