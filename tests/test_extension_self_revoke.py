"""Synthetic extension can revoke only its own origin-bound credential."""

import sqlite3
import unittest
from contextlib import closing

import test_device_http as fixture

ORIGIN = "chrome-extension://" + "a" * 32
OTHER = "chrome-extension://" + "b" * 32
PATH = "/api/v1/device/revoke"


class ExtensionSelfRevokeTests(unittest.TestCase):
    setUp = fixture.DeviceHttpTests.setUp
    tearDown = fixture.DeviceHttpTests.tearDown

    def device(self, scopes, origin=ORIGIN):
        code = self.client.post("/api/v1/devices/pairing-codes/extension", json={"scopes": scopes, "origin": origin},
                                headers={**self.headers, "X-CSRF-Token": self.csrf}).json()["code"]
        return self.client.post("/api/v1/devices/enroll", json={"code": code}, headers={"Origin": origin}).json()

    def test_self_revoke_requires_binding_and_cannot_revoke_another_device(self):
        first, second = self.device("config"), self.device("heartbeat")
        headers = {"Origin": ORIGIN, "Authorization": "Bearer " + first["token"]}
        self.assertNotEqual(self.client.post(PATH, json={"device_id": second["device_id"]}, headers=headers).status_code, 204)
        self.assertNotEqual(self.client.post(PATH, json={"device_id": first["device_id"]}, headers={**headers, "Origin": OTHER}).status_code, 204)
        self.assertNotEqual(self.client.post(PATH, json={"device_id": first["device_id"]}, headers={"Authorization": headers["Authorization"]}).status_code, 204)
        self.assertNotEqual(self.client.post(PATH, json={"device_id": first["device_id"]}, headers={**headers, "Authorization": "Bearer invalid"}).status_code, 204)
        self.assertEqual(self.client.post(PATH, json={"device_id": first["device_id"], "extra": "x"}, headers=headers).status_code, 400)
        result = self.client.post(PATH, json={"device_id": first["device_id"]}, headers=headers)
        self.assertEqual(result.status_code, 204)
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertNotEqual(self.client.post(PATH, json={"device_id": first["device_id"]}, headers=headers).status_code, 204)
        heartbeat = self.client.post("/api/v1/device/heartbeat", json={"device_id": second["device_id"]},
                                     headers={"Origin": ORIGIN, "Authorization": "Bearer " + second["token"]})
        self.assertEqual(heartbeat.status_code, 204)
        with closing(sqlite3.connect(self.path)) as connection:
            audit = connection.execute("SELECT actor,status FROM security_audit WHERE event_type='device_revoke'").fetchall()
        self.assertEqual(audit, [("device", "success")])

    def test_preflight_is_limited_to_allowed_method_and_headers(self):
        self.device("ingest")
        headers = {"Origin": ORIGIN, "Access-Control-Request-Method": "POST",
                   "Access-Control-Request-Headers": "authorization,content-type"}
        result = self.client.options(PATH, headers=headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["access-control-allow-methods"], "POST")
        self.assertNotIn("access-control-allow-credentials", result.headers)
        self.assertNotEqual(self.client.options(PATH, headers={**headers, "Access-Control-Request-Method": "GET"}).status_code, 200)

    def test_other_approved_origin_and_every_scope(self):
        self.device("config", OTHER)
        for scope in ("ingest", "heartbeat", "config"):
            with self.subTest(scope=scope):
                device = self.device(scope)
                headers = {"Origin": OTHER, "Authorization": "Bearer " + device["token"]}
                self.assertNotEqual(self.client.post(PATH, json={"device_id": device["device_id"]}, headers=headers).status_code, 204)
                result = self.client.post(PATH, json={"device_id": device["device_id"]}, headers={**headers, "Origin": ORIGIN})
                self.assertEqual(result.status_code, 204)
