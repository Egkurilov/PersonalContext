"""Synthetic lost-response retry never restores other extension access."""

import sqlite3
import unittest
from contextlib import closing

import test_device_http as fixture

ORIGIN = "chrome-extension://" + "a" * 32
OTHER = "chrome-extension://" + "b" * 32
PATH = "/api/v1/device/revoke"


class ExtensionRevokeRetryTests(unittest.TestCase):
    setUp = fixture.DeviceHttpTests.setUp
    tearDown = fixture.DeviceHttpTests.tearDown

    def test_retry_after_commit_has_no_new_audit_or_other_access(self):
        code = self.client.post("/api/v1/devices/pairing-codes/extension", headers={**self.headers, "X-CSRF-Token": self.csrf},
                                json={"scopes": "config,heartbeat", "origin": ORIGIN}).json()["code"]
        device = self.client.post("/api/v1/devices/enroll", json={"code": code}, headers={"Origin": ORIGIN}).json()
        headers = {"Origin": ORIGIN, "Authorization": "Bearer " + device["token"]}
        body = {"device_id": device["device_id"]}
        self.assertEqual(self.client.post(PATH, json=body, headers=headers).status_code, 204)
        self.assertEqual(self.client.post(PATH, json=body, headers=headers).status_code, 204)
        preflight = {"Origin": ORIGIN, "Access-Control-Request-Method": "POST",
                     "Access-Control-Request-Headers": "authorization,content-type"}
        self.assertEqual(self.client.options(PATH, headers=preflight).status_code, 200)
        self.assertNotEqual(self.client.options("/api/v1/device/config", headers=preflight).status_code, 200)
        self.assertNotEqual(self.client.post(PATH, json=body, headers={**headers, "Origin": OTHER}).status_code, 204)
        self.assertNotEqual(self.client.post(PATH, json=body, headers={**headers, "Authorization": "Bearer invalid"}).status_code, 204)
        self.assertNotEqual(self.client.post(PATH, json={"device_id": "22222222-2222-4222-8222-222222222222"}, headers=headers).status_code, 204)
        self.assertNotEqual(self.client.post(PATH, json=body, headers={"Authorization": headers["Authorization"]}).status_code, 204)
        self.assertNotEqual(self.client.post("/api/v1/device/heartbeat", json=body, headers=headers).status_code, 204)
        self.assertNotEqual(self.client.post("/api/v1/device/config", json={}, headers={**headers, "X-Device-Id": device["device_id"]}).status_code, 200)
        with closing(sqlite3.connect(self.path)) as connection:
            count = connection.execute("SELECT count(*) FROM security_audit WHERE event_type='device_revoke'").fetchone()[0]
        self.assertEqual(count, 1)

    def test_owner_revocation_can_be_confirmed_by_same_device_only(self):
        code = self.client.post("/api/v1/devices/pairing-codes/extension", headers={**self.headers, "X-CSRF-Token": self.csrf},
                                json={"scopes": "config", "origin": ORIGIN}).json()["code"]
        device = self.client.post("/api/v1/devices/enroll", json={"code": code}, headers={"Origin": ORIGIN}).json()
        self.assertEqual(self.client.post(f"/api/v1/devices/{device['device_id']}/revoke",
                                          headers={**self.headers, "X-CSRF-Token": self.csrf}).status_code, 204)
        result = self.client.post(PATH, json={"device_id": device["device_id"]},
                                  headers={"Origin": ORIGIN, "Authorization": "Bearer " + device["token"]})
        self.assertEqual(result.status_code, 204)
