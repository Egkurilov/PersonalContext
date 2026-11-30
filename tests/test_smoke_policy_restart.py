"""Synthetic readiness timeouts must not skip the frozen policy checks."""

import io
import json
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from scripts.smoke_policy_restart import restart_and_check


def response(status, data=None):
    result = io.BytesIO(json.dumps(data).encode() if data is not None else b"")
    result.status = status
    return result


class FrozenPolicyRestartTests(unittest.TestCase):
    def test_read_timeout_and_connection_error_retry_before_policy_check(self):
        old, restarted, opener = Mock(), Mock(), Mock()
        restarted.poll.return_value = None
        opener.open.side_effect = [TimeoutError("synthetic"), URLError("synthetic"), response(200),
                                   response(200, {"paused": False, "local_paused": True, "effective_paused": True})]
        with (patch("scripts.smoke_policy_restart.subprocess.Popen", return_value=restarted),
              patch("scripts.smoke_policy_restart.time.sleep")):
            self.assertIs(restart_and_check(old, "synthetic.exe", {}, opener, "http://127.0.0.1"), restarted)
        self.assertEqual(opener.open.call_count, 4)
        self.assertTrue(opener.open.call_args_list[-1].args[0].endswith("/api/v1/privacy/policy"))
        restarted.terminate.assert_not_called()

    def test_deadline_failure_terminates_child_without_reading_policy(self):
        old, restarted, opener = Mock(), Mock(), Mock()
        restarted.poll.return_value = None
        opener.open.side_effect = TimeoutError("synthetic")
        with (patch("scripts.smoke_policy_restart.subprocess.Popen", return_value=restarted),
              patch("scripts.smoke_policy_restart.time.sleep"),
              patch("scripts.smoke_policy_restart.time.monotonic", side_effect=[0, 0, 31]),
              self.assertRaises(RuntimeError)):
            restart_and_check(old, "synthetic.exe", {}, opener, "http://127.0.0.1")
        restarted.terminate.assert_called_once()
        self.assertEqual(opener.open.call_count, 1)

    def test_bad_policy_after_timeout_still_fails(self):
        old, restarted, opener = Mock(), Mock(), Mock()
        restarted.poll.return_value = None
        opener.open.side_effect = [TimeoutError("synthetic"), response(200),
                                   response(200, {"paused": False, "local_paused": False, "effective_paused": False})]
        with (patch("scripts.smoke_policy_restart.subprocess.Popen", return_value=restarted),
              patch("scripts.smoke_policy_restart.time.sleep"), self.assertRaises(AssertionError)):
            restart_and_check(old, "synthetic.exe", {}, opener, "http://127.0.0.1")
        restarted.terminate.assert_called_once()
