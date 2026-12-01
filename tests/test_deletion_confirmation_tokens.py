"""Synthetic owner preview tokens bind the selection and are consumed once."""

import unittest

from personalcontext.ingest.deletion.confirm.tokens import ConfirmationTokens
from personalcontext.ingest.deletion.preview.snapshot import PreviewSnapshot


class ConfirmationTokensTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.tokens = ConfirmationTokens(clock=lambda: self.now, limit=2, lifetime=30)
        self.snapshot = PreviewSnapshot({"scope": "event", "events": 1, "contents": 0, "jobs": 1},
                                        100, 1000, 2, "binding", ("source", "source-key"))
        self.session = "a" * 43
        self.event = "11111111-1111-4111-8111-111111111111"

    def test_consumed_once_and_bound_to_session_event_scope_and_counts(self):
        for session, event, scope, counts in [
            ("b" * 43, self.event, "event", {"events": 1, "contents": 0, "jobs": 1}),
            (self.session, "22222222-2222-4222-8222-222222222222", "event", {"events": 1, "contents": 0, "jobs": 1}),
            (self.session, self.event, "content", {"events": 1, "contents": 0, "jobs": 1}),
            (self.session, self.event, "event", {"events": 1, "contents": 1, "jobs": 1}),
        ]:
            token = self.tokens.issue(self.session, self.event, self.snapshot)
            self.assertIsNone(self.tokens.consume(token, session, event, scope, counts))
        token = self.tokens.issue(self.session, self.event, self.snapshot)
        counts = {"events": 1, "contents": 0, "jobs": 1}
        self.assertEqual(self.tokens.consume(token, self.session, self.event, "event", counts), self.snapshot)
        self.assertIsNone(self.tokens.consume(token, self.session, self.event, "event", counts))

    def test_expiry_capacity_and_invalid_secrets_fail_closed(self):
        first = self.tokens.issue(self.session, self.event, self.snapshot)
        self.tokens.issue(self.session, self.event, self.snapshot)
        with self.assertRaises(RuntimeError):
            self.tokens.issue(self.session, self.event, self.snapshot)
        self.now += 30
        self.assertIsNone(self.tokens.consume(first, self.session, self.event, "event",
                                               {"events": 1, "contents": 0, "jobs": 1}))
        self.assertIsInstance(self.tokens.issue(self.session, self.event, self.snapshot), str)
        self.assertIsNone(self.tokens.consume("bad", self.session, self.event, "event", {}))

    def test_restart_and_monotonic_rollback_invalidate_pending_tokens(self):
        token = self.tokens.issue(self.session, self.event, self.snapshot)
        counts = {"events": 1, "contents": 0, "jobs": 1}
        restarted = ConfirmationTokens(clock=lambda: self.now)
        self.assertIsNone(restarted.consume(token, self.session, self.event, "event", counts))
        self.now -= 1
        with self.assertRaises(RuntimeError):
            self.tokens.consume(token, self.session, self.event, "event", counts)
        self.now += 1
        self.assertIsNone(self.tokens.consume(token, self.session, self.event, "event", counts))
