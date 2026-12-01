"""Synthetic event conversion preserves exact time and never invents duration."""

import unittest
import warnings
from fractions import Fraction

from test_web_visit_ledger import synthetic_event

from personalcontext.ingest.active.model import ActivePayload, WebActive
from personalcontext.ingest.browser.model import BrowserProvenance
from personalcontext.ingest.media.model import MediaPlay
from personalcontext.ingest.visit.model import WebVisit
from personalcontext.ingest.windows.model import AppActive
from personalcontext.ingest.windows.state import WindowsState
from personalcontext.timeline.conversion.event import convert_event
from personalcontext.timeline.intervals.model import Interval
from personalcontext.timeline.intervals.summary import summarize
from personalcontext.timeline.segments.build import build_slices

DEVICE = "22222222-2222-4222-8222-222222222222"
SOURCE = "33333333-3333-4333-8333-333333333333"
EVENT = "11111111-1111-4111-8111-111111111111"


def browser_interval(**changes):
    value = synthetic_event(DEVICE, SOURCE) | {"event_id": EVENT, "kind": "web_active", "granularity": "interval",
        "started_at": "1970-01-01T00:00:00.0001Z", "ended_at": "1970-01-01T00:00:01.0001Z",
        "observed_at": "1970-01-01T00:00:01.0001Z", "duration_ms": 1000, "quality": "measured",
        "payload": {"domain": "example.org", "url": "https://example.org/article", "title": "Synthetic", "foreground": True}}
    return WebActive.model_validate(value | changes)


class ExactEventTimeTests(unittest.TestCase):
    def test_fractional_overlap_and_pre_epoch_remain_exact(self):
        converted = convert_event(browser_interval())
        self.assertEqual(converted.status, "interval")
        self.assertEqual((converted.interval.start_ms, converted.interval.end_ms), (Fraction(1, 10), Fraction(10001, 10)))
        historical = convert_event(browser_interval(started_at="1969-12-31T23:59:59.0001Z",
            ended_at="1970-01-01T00:00:00.0001Z", observed_at="1970-01-01T00:00:00.0001Z"))
        self.assertEqual((historical.interval.start_ms, historical.interval.end_ms), (Fraction(-9999, 10), Fraction(1, 10)))
        rows = [Interval("a", "app_active", Fraction(1, 10), Fraction(10001, 10), "measured"),
                Interval("b", "app_active", 1000, 2000, "measured")]
        result = summarize(rows)
        self.assertEqual(result.wall_ms, Fraction(19999, 10))
        self.assertTrue(result.concurrent)

    def test_long_decimal_precision_remains_exact(self):
        decimals = "0" * 103 + "1"
        converted = convert_event(browser_interval(started_at=f"1970-01-01T00:00:00.{decimals}Z",
            ended_at=f"1970-01-01T00:00:01.{decimals}Z", observed_at=f"1970-01-01T00:00:01.{decimals}Z"))
        self.assertEqual(converted.interval.start_ms, Fraction(1, 10**101))
        self.assertEqual(converted.interval.end_ms - converted.interval.start_ms, 1000)
        measured = summarize([Interval("a", "app_active", 0, 1000, "measured"),
                              Interval("b", "app_active", converted.interval.start_ms, converted.interval.end_ms, "measured")])
        self.assertEqual(measured.wall_ms, 1000 + Fraction(1, 10**101))

    def test_point_unknown_zero_and_unproven_end_are_explicit(self):
        visit = WebVisit.model_validate(synthetic_event(DEVICE, SOURCE) | {"event_id": EVENT})
        self.assertEqual((convert_event(visit).status, convert_event(visit).interval), ("point", None))
        missing = browser_interval(ended_at=None, duration_ms=None)
        self.assertEqual((convert_event(missing).status, convert_event(missing).interval), ("missing_duration", None))
        zero = browser_interval(ended_at="1970-01-01T00:00:00.0001Z", duration_ms=0)
        self.assertEqual(convert_event(zero).status, "zero_duration")
        before_end = browser_interval(observed_at="1970-01-01T00:00:00.9999Z")
        self.assertEqual(convert_event(before_end).status, "unproven_end")

    def test_lock_point_is_not_converted_to_an_interval(self):
        value = synthetic_event(DEVICE, SOURCE) | {"event_id": EVENT, "kind": "lock", "payload": {},
            "provenance": {"collector": "windows", "collector_version": "1.0.0", "import_id": None}}
        converted = convert_event(WindowsState.model_validate(value))
        self.assertEqual((converted.status, converted.event_id, converted.interval), ("point", EVENT, None))

    def test_windows_and_media_models_keep_evidence_and_policy(self):
        base = vars(browser_interval()) | {"quality": "measured"}
        windows = {"collector": "windows", "collector_version": "1.0.0", "import_id": None}
        app = AppActive.model_validate(base | {"kind": "app_active", "provenance": windows,
                                               "payload": {"app": "synthetic-app", "title": None}})
        idle = WindowsState.model_validate(base | {"kind": "idle", "provenance": windows, "payload": {}})
        media = MediaPlay.model_validate(base | {"kind": "media_play", "payload": {"domain": "example.org",
            "url": "https://example.org/article", "title": "Synthetic", "foreground": True,
            "media_id": None, "author": None}})
        for event in (app, idle, media):
            with self.subTest(kind=event.kind):
                result = convert_event(event)
                self.assertEqual(result.status, "interval")
                self.assertEqual((result.interval.event_id, result.interval.kind, result.interval.policy_version),
                                 (event.event_id, event.kind, event.policy_version))

    def test_imported_quality_is_not_promoted_to_measured(self):
        imported = convert_event(browser_interval(quality="imported")).interval
        measured = convert_event(browser_interval(event_id="44444444-4444-4444-8444-444444444444")).interval
        slices = build_slices([imported, measured])
        self.assertEqual(slices[0].activity_quality, "mixed")
        self.assertEqual({ref.quality for ref in slices[0].activity_evidence}, {"imported", "measured"})
        self.assertEqual(build_slices([imported])[0].activity_quality, "imported")

    def test_constructed_invalid_model_is_revalidated_without_echo(self):
        valid = browser_interval()
        forged = WebActive.model_construct(**(vars(valid) | {"event_id": "synthetic-forbidden-value"}))
        with self.assertRaisesRegex(ValueError, "^Invalid timeline event$"):
            convert_event(forged)

    def test_constructed_nested_payload_and_provenance_are_revalidated(self):
        valid = browser_interval()
        bad_payload = ActivePayload.model_construct(domain="example.org", url="https://example.org/",
                                                     title="Synthetic", foreground=False)
        bad_provenance = BrowserProvenance.model_construct(collector="other", collector_version="1.0.0", import_id=None)
        for field, value in (("payload", bad_payload), ("provenance", bad_provenance)):
            forged = WebActive.model_construct(**(vars(valid) | {field: value}))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^Invalid timeline event$"):
                convert_event(forged)
        invalid = ActivePayload.model_construct(domain="example.org", url="https://example.org/",
                                                title="synthetic-canary", foreground="synthetic-canary")
        forged = WebActive.model_construct(**(vars(valid) | {"payload": invalid}))
        with warnings.catch_warnings(record=True) as caught, self.assertRaises(ValueError) as error:
            warnings.simplefilter("always")
            convert_event(forged)
        self.assertNotIn("synthetic-canary", str(error.exception))
        self.assertFalse(any("synthetic-canary" in str(value.message) for value in caught))

