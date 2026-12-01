"""Preparing synthetic source consent cannot resume the capture latch."""

import unittest

import test_policy_http as fixture


class PausedSourceConsentTests(unittest.TestCase):
    setUp = fixture.PolicyHttpTests.setUp
    tearDown = fixture.PolicyHttpTests.tearDown

    def test_versioned_paused_grants_never_resume_capture(self):
        path = "/api/v1/privacy/policy"
        draft = self.draft | {"paused": True, "denied": ["synthetic-blocked"], "ttl": 86400}
        self.assertEqual(self.client.patch(path, json=draft, headers=self.origin).status_code, 403)
        response = self.client.patch(path, json=draft, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        policy = self.client.get(path).json()
        self.assertTrue(policy["paused"])
        self.assertTrue(policy["effective_paused"])
        self.assertEqual(policy["denied"], ["synthetic-blocked"])
        self.assertEqual(policy["grants"], [{"source": "synthetic-source", "scope": "metadata"}])
        self.assertEqual(self.client.patch(path, json=draft, headers=self.headers).status_code, 409)
        self.assertTrue(self.client.app.state.capture_latch.is_paused())
