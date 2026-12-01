"""Synthetic extension config requires origin binding and device authorization."""

import unittest

import test_device_http as fixture

EXTENSION = "chrome-extension://" + "a" * 32
OTHER = "chrome-extension://" + "b" * 32
PATH = "/api/v1/device/config"


class ExtensionConfigPostTests(unittest.TestCase):
    setUp = fixture.DeviceHttpTests.setUp
    tearDown = fixture.DeviceHttpTests.tearDown

    def set_up_device(self, scopes="config"):
        code = self.client.post("/api/v1/devices/pairing-codes/extension", json={"scopes": scopes, "origin": EXTENSION},
                                headers={**self.headers, "X-CSRF-Token": self.csrf}).json()["code"]
        return self.client.post("/api/v1/devices/enroll", json={"code": code}, headers={"Origin": EXTENSION}).json()

    def test_post_matches_get_and_requires_origin_token_scope_and_device(self):
        device = self.set_up_device()
        headers = {"Origin": EXTENSION, "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]}
        current = self.client.get(PATH, headers=headers)
        posted = self.client.post(PATH, json={}, headers=headers)
        self.assertEqual(current.status_code, 200)
        self.assertEqual(posted.status_code, 200)
        actual, expected = posted.json(), current.json()
        actual_expiry, expected_expiry = actual.pop("expires_at"), expected.pop("expires_at")
        if actual["paused"]:
            self.assertGreaterEqual(actual_expiry, expected_expiry)
        else:
            self.assertEqual(actual_expiry, expected_expiry)
        self.assertEqual(actual, expected)
        self.assertEqual(posted.headers["cache-control"], "no-store")
        self.assertNotEqual(self.client.post(PATH, json={}, headers={**headers, "Origin": OTHER}).status_code, 200)
        self.assertNotEqual(self.client.post(PATH, json={}, headers={key: value for key, value in headers.items() if key != "Origin"}).status_code, 200)
        self.assertNotEqual(self.client.post(PATH, json={}, headers={**headers, "Authorization": "Bearer invalid"}).status_code, 200)
        self.assertNotEqual(self.client.post(PATH, json={}, headers={**headers, "X-Device-Id": "invalid"}).status_code, 200)
        self.assertEqual(self.client.post(PATH, json={"extra": 1}, headers=headers).status_code, 400)
        self.assertEqual(self.client.post(PATH, content=b"not-json", headers=headers).status_code, 400)
        self.assertEqual(self.client.post(PATH, content=b" " * 4097, headers={**headers, "Content-Type": "application/json"}).status_code, 413)
        owner = {**self.headers, "X-CSRF-Token": self.csrf}
        self.assertEqual(self.client.post(f"/api/v1/devices/{device['device_id']}/revoke", headers=owner).status_code, 204)
        self.assertNotEqual(self.client.post(PATH, json={}, headers=headers).status_code, 200)

    def test_preflight_is_narrow_and_ingest_scope_is_not_config_scope(self):
        device = self.set_up_device("ingest")
        headers = {"Origin": EXTENSION, "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]}
        preflight = self.client.options(PATH, headers={"Origin": EXTENSION, "Access-Control-Request-Method": "POST",
                                                       "Access-Control-Request-Headers": "authorization,content-type,x-device-id"})
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.headers["access-control-allow-methods"], "POST")
        self.assertNotIn("access-control-allow-credentials", preflight.headers)
        self.assertNotEqual(self.client.post(PATH, json={}, headers=headers).status_code, 200)
        self.assertNotEqual(self.client.options(PATH, headers={"Origin": EXTENSION, "Access-Control-Request-Method": "PUT"}).status_code, 200)
