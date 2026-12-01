"""Paused source consent must validate devices in the policy transaction."""

import unittest
from functools import partial

import test_sources_http as fixture


class RegisteredConsentTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown
    create = fixture.SourcesHttpTests.create

    def setUpSources(self):
        first = self.create(self.devices[0]).json()["source_id"]
        second = self.create(self.devices[1], "windows").json()["source_id"]
        draft = {"version": 1, "paused": True, "ttl": 86400, "allowed": [first, second], "denied": [],
                 "grants": [{"source": first, "scope": "metadata"}, {"source": second, "scope": "text"}]}
        return first, second, draft

    def test_registered_sources_save_only_while_paused(self):
        first, second, draft = self.setUpSources()
        path = "/api/v1/privacy/policy/registered"
        self.assertEqual(self.client.patch(path, json={**draft, "paused": False}, headers=self.owner_headers).status_code, 400)
        self.assertEqual(self.client.patch(path, json=draft, headers={"Origin": fixture.ORIGIN}).status_code, 403)
        self.assertEqual(self.client.patch(path, json=draft, headers=self.owner_headers).status_code, 200)
        saved = self.client.get("/api/v1/privacy/policy").json()
        self.assertTrue(saved["effective_paused"])
        self.assertEqual(set(saved["allowed"]), {first, second})
        self.assertEqual(self.client.patch(path, json=draft, headers=self.owner_headers).status_code, 409)

    def test_revocation_after_selection_cannot_store_any_grants(self):
        _first, _second, draft = self.setUpSources()
        self.assertEqual(self.client.post(f"/api/v1/devices/{self.devices[1]['device_id']}/revoke",
                                          headers=self.owner_headers).status_code, 204)
        response = self.client.patch("/api/v1/privacy/policy/registered", json=draft, headers=self.owner_headers)
        self.assertEqual(response.status_code, 403)
        saved = self.client.get("/api/v1/privacy/policy").json()
        self.assertEqual(saved["version"], 1)
        self.assertEqual(saved["grants"], [])
        self.assertTrue(saved["effective_paused"])

    def test_unknown_source_and_removal_of_existing_denies_are_rejected(self):
        _first, _second, draft = self.setUpSources()
        existing = {"version": 1, "paused": True, "ttl": 600, "allowed": [], "denied": ["synthetic-denied"], "grants": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=existing, headers=self.owner_headers).status_code, 200)
        path = "/api/v1/privacy/policy/registered"
        self.assertEqual(self.client.patch(path, json={**draft, "version": 2}, headers=self.owner_headers).status_code, 403)
        unknown = "00000000-0000-4000-8000-000000000001"
        invalid = {**draft, "version": 2, "denied": ["synthetic-denied"], "allowed": [unknown],
                   "grants": [{"source": unknown, "scope": "metadata"}]}
        self.assertEqual(self.client.patch(path, json=invalid, headers=self.owner_headers).status_code, 403)
        saved = self.client.get("/api/v1/privacy/policy").json()
        self.assertEqual(saved["version"], 2)
        self.assertEqual(saved["denied"], ["synthetic-denied"])
        self.assertEqual(saved["grants"], [])

    def test_device_without_ingest_scope_and_missing_grant_are_rejected(self):
        _first, second, draft = self.setUpSources()
        path = "/api/v1/privacy/policy/registered"
        incomplete = {**draft, "grants": [draft["grants"][0]]}
        self.assertEqual(self.client.patch(path, json=incomplete, headers=self.owner_headers).status_code, 403)
        writer = self.client.app.state.scheduler.writer
        self.client.portal.call(partial(writer.submit, lambda c: c.execute(
            "UPDATE devices SET scope_mask=4 WHERE device_id=?", (self.devices[1]["device_id"],))))
        self.assertEqual(self.client.patch(path, json=draft, headers=self.owner_headers).status_code, 403)
        saved = self.client.get("/api/v1/privacy/policy").json()
        self.assertEqual(saved["version"], 1)
        self.assertNotIn(second, saved["allowed"])
