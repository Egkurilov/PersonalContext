"""Unapproved synthetic events must not be passed to the trusted classifier."""

import json
import sqlite3
import sys
import unittest
import uuid
from contextlib import closing

import test_ingest_transport_race as fixture
from test_sanitizer_auth_paths import AUTH_PATHS

from personalcontext.ingest.deletion.store import append_identity
from personalcontext.privacy.sanitizer.rules import SanitizerContext


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class IngestTransportPrefilterTests(unittest.TestCase):
    setUp = fixture.IngestTransportRaceTests.setUp
    tearDown = fixture.IngestTransportRaceTests.tearDown
    create = fixture.IngestTransportRaceTests.create
    enable_synthetic = fixture.IngestTransportRaceTests.enable_synthetic
    post = fixture.IngestTransportRaceTests.post
    prepare_event = fixture.IngestTransportRaceTests.prepare_event

    def test_mixed_batch_classifies_only_authorized_item(self):
        device, _source, allowed = self.prepare_event()
        allowed["payload"]["url"] = "https://" + "synthetic-user:synthetic-pass@" + "example.org/article?tracking=synthetic"
        denied_source = self.create(device).json()["source_id"]
        denied = allowed | {"event_id": str(uuid.uuid4()), "source_id": denied_source,
                            "source_event_key": "denied-synthetic", "payload": allowed["payload"] | {
                                "title": "synthetic denied marker"}}
        denied_domain = allowed | {"event_id": str(uuid.uuid4()), "source_event_key": "denied-domain",
                                   "payload": {"domain": "unapproved.example", "url": "https://unapproved.example/",
                                               "title": "synthetic blocked domain marker"}}
        denied_title = allowed | {"event_id": str(uuid.uuid4()), "source_event_key": "denied-title",
                                  "payload": allowed["payload"] | {"title": "api" + "_key=synthetic-value"}}
        unknown_field = allowed | {"event_id": str(uuid.uuid4()), "source_event_key": "unknown-field",
                                   "form_field": "synthetic forbidden field"}
        observed = []
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        def classify(_device, _origin, raw):
            observed.append(json.loads(raw))
            return context
        self.client.app.state.ingest_classifier = classify
        response = self.post(device, [allowed, denied, denied_domain, denied_title, unknown_field])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], ["accepted", "rejected", "rejected", "rejected", "rejected"])
        self.assertEqual(response.json()["codes"], [None, "not_permitted", "not_permitted", "not_permitted", "invalid_event"])
        self.assertEqual(len(observed), 1)
        self.assertEqual(len(observed[0]), 1)
        self.assertNotIn("synthetic denied marker", json.dumps(observed[0]))
        self.assertNotIn("synthetic blocked domain marker", json.dumps(observed[0]))
        self.assertNotIn("synthetic-value", json.dumps(observed[0]))
        self.assertNotIn("synthetic forbidden field", json.dumps(observed[0]))
        self.assertNotIn("tracking=synthetic", json.dumps(observed[0]))
        self.assertNotIn("synthetic-user", json.dumps(observed[0]))
        self.assertNotIn("synthetic-pass", json.dumps(observed[0]))
        canonical = allowed | {"payload": allowed["payload"] | {"url": "https://example.org/article"}}
        self.assertEqual(self.post(device, [canonical]).json()["results"], ["duplicate"])

    def test_marked_event_never_reaches_classifier(self):
        device, source, event = self.prepare_event()
        append_identity(self.client.app.state.deletion_root, event["event_id"], source, event["source_event_key"])
        observed = []
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        self.client.app.state.ingest_classifier = lambda *_args: observed.append(True) or context
        variants = [event, event | {"event_id": str(uuid.uuid4())}, event | {"source_event_key": "other-key"}]
        response = self.post(device, variants)
        self.assertEqual(response.json()["results"], ["rejected"] * 3)
        self.assertEqual(response.json()["codes"], ["not_permitted"] * 3)
        self.assertEqual(observed, [])

    def test_auth_paths_never_reach_classifier_or_ledger(self):
        device, _source, event = self.prepare_event()
        observed = []
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        self.client.app.state.ingest_classifier = lambda *_args: observed.append(True) or context
        events = [event | {"event_id": str(uuid.uuid4()), "source_event_key": f"synthetic-auth-{index}",
                  "payload": event["payload"] | {"url": "https://example.org" + path}}
                  for index, path in enumerate(AUTH_PATHS)]
        response = self.post(device, events)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], ["rejected"] * len(events))
        self.assertEqual(observed, [])
        with closing(sqlite3.connect(self.client.app.state.scheduler.writer.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
