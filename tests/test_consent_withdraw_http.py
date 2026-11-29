"""Consent withdrawal uses the existing guarded policy transaction."""

import unittest

import test_policy_http as fixture


class ConsentWithdrawalTests(unittest.TestCase):
    setUp = fixture.PolicyHttpTests.setUp
    tearDown = fixture.PolicyHttpTests.tearDown

    def test_withdrawal_preserves_deny_and_revokes_grants(self):
        path = "/api/v1/privacy/policy"
        draft = self.draft | {"denied": ["synthetic-denied"]}
        self.assertEqual(self.client.patch(path, json=draft, headers=self.headers).status_code, 200)
        withdrawal = {"version": 2, "paused": True, "ttl": 1, "allowed": [],
                      "denied": ["synthetic-denied"], "grants": []}
        self.assertEqual(self.client.patch(path, json=withdrawal, headers=self.origin).status_code, 403)
        self.assertEqual(self.client.patch(path, json=withdrawal, headers=self.headers).status_code, 200)
        policy = self.client.get(path).json()
        self.assertEqual(policy["version"], 3)
        self.assertTrue(policy["effective_paused"])
        self.assertEqual(policy["allowed"], [])
        self.assertEqual(policy["grants"], [])
        self.assertEqual(policy["denied"], ["synthetic-denied"])
        self.assertEqual(self.client.patch(path, json=withdrawal, headers=self.headers).status_code, 409)
        self.assertTrue(self.client.get(path).json()["effective_paused"])

    def test_unauthenticated_withdrawal_is_rejected(self):
        self.client.cookies.clear()
        withdrawal = {"version": 1, "paused": True, "ttl": 1, "allowed": [], "denied": [], "grants": []}
        self.assertEqual(self.client.patch("/api/v1/privacy/policy", json=withdrawal, headers=self.headers).status_code, 403)
