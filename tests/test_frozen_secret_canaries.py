"""Synthetic canary checks must fail safely and never echo secret values."""

import unittest
from types import SimpleNamespace

from scripts.smoke_secret_canaries import collect_session, verify_canaries


class FrozenSecretCanaryTests(unittest.TestCase):
    def test_requires_single_session_cookie(self):
        values = []
        cookie = SimpleNamespace(name="pc_session", value="synthetic-session-value")
        collect_session([cookie], values)
        self.assertEqual(values, [cookie.value])
        for cookies in ([], [cookie, cookie]):
            with self.subTest(count=len(cookies)), self.assertRaises(AssertionError):
                collect_session(cookies, values)

    def test_clean_outputs_with_both_positive_controls_pass(self):
        verify_canaries(b"Invalid HTTP request received\n" * 2, b'{"events":[]}', ["synthetic-secret-value"])

    def test_missing_control_or_invalid_canary_fails(self):
        for logs, secrets in ((b"", ["synthetic-secret-value"]),
                              (b"Invalid HTTP request received", ["synthetic-secret-value"]),
                              (b"Invalid HTTP request received\n" * 2, []),
                              (b"Invalid HTTP request received\n" * 2, ["short"])):
            with self.subTest(logs=logs, count=len(secrets)), self.assertRaises(AssertionError):
                verify_canaries(logs, b"{}", secrets)

    def test_secret_in_either_output_fails_without_echo(self):
        sample = "synthetic-example-value"
        control = b"Invalid HTTP request received\n" * 2
        for logs, audit in ((control + sample.encode(), b"{}"), (control, sample.encode())):
            with self.subTest(location="logs" if sample.encode() in logs else "audit"):
                with self.assertRaises(AssertionError) as failure:
                    verify_canaries(logs, audit, [sample])
                self.assertNotIn(sample, str(failure.exception))
