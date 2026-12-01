"""Only an owner-approved extension origin may reach the disabled ingest route."""

import unittest

import test_sources_http as fixture

ORIGIN = "chrome-extension://" + "a" * 32
OTHER = "chrome-extension://" + "b" * 32


class IngestExtensionTransportTests(unittest.TestCase):
    setUp = fixture.SourcesHttpTests.setUp
    tearDown = fixture.SourcesHttpTests.tearDown

    def test_only_approved_origin_can_preflight_and_default_post_is_disabled(self):
        issued = self.client.post("/api/v1/devices/pairing-codes/extension", headers=self.owner_headers,
                                  json={"scopes": "ingest", "origin": ORIGIN})
        code = issued.json()["code"]
        device = self.client.post("/api/v1/devices/enroll", headers={"Origin": ORIGIN}, json={"code": code}).json()
        preflight = {"Access-Control-Request-Method": "POST",
                     "Access-Control-Request-Headers": "authorization,content-type,x-device-id"}
        for path in ("/api/v1/ingest/batch", "/api/v1/ingest/confirm"):
            with self.subTest(path=path):
                good = self.client.options(path, headers={**preflight, "Origin": ORIGIN})
                self.assertEqual(good.status_code, 200)
                self.assertEqual(good.headers["access-control-allow-origin"], ORIGIN)
                self.assertNotIn("access-control-allow-credentials", good.headers)
                self.assertEqual(self.client.options(path, headers={**preflight, "Origin": OTHER}).status_code, 403)
                response = self.client.post(path, json=[], headers={"Origin": ORIGIN,
                    "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN)
