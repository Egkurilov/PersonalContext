"""Common authentication routes must not pass the synthetic sanitizer."""

import unittest

import test_sanitizer_preview_http as fixture

from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.privacy.sanitizer.web import sanitize_web

AUTH_PATHS = (
    "/sign_in", "/sign-in", "/SIGNIN", "/log-in", "/log_in", "/log-out", "/log_out",
    "/sign-out", "/sign_out", "/sign-up", "/sign_up", "/signup", "/oauth2",
    "/authorization", "/authenticate", "/authentication", "/register", "/registration",
    "/sso", "/oidc", "/openid", "/mfa", "/2fa", "/two-factor", "/multi_factor", "/webauthn", "/passkeys",
    "/%73ign%5Fin", "/log%252Din", "/%6fauth2", "/%EF%BC%AC%EF%BC%AF%EF%BC%A7%EF%BC%8D%EF%BC%A9%EF%BC%AE",
)


class AuthPathTests(unittest.TestCase):
    def test_known_auth_variants_rejected_without_blocking_unrelated_words(self):
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        for path in AUTH_PATHS:
            with self.subTest(path=path):
                self.assertIsNone(sanitize_web({"url": "https://example.org" + path}, context))
        for path in ("/articles/signature", "/authors", "/accountant", "/design_in_context"):
            with self.subTest(path=path):
                self.assertIsNotNone(sanitize_web({"url": "https://example.org" + path}, context))


class PreviewAuthPathTests(unittest.TestCase):
    setUp = fixture.SanitizerPreviewHttpTests.setUp
    tearDown = fixture.SanitizerPreviewHttpTests.tearDown

    def test_preview_drops_encoded_auth_path_without_echo(self):
        url = "https://example.org/%73ign%5Fin?synthetic_marker=1"
        body = {"kind": "web", "source": "example.org", "data": {"url": url}}
        response = self.client.post("/api/v1/privacy/preview", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["result"])
        self.assertNotIn("synthetic_marker", response.text)
        self.assertTrue(self.client.get("/api/v1/privacy/policy").json()["effective_paused"])
