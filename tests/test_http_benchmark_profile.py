"""Synthetic profiling restores instrumented functions and does not expose inputs."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from http_benchmark_profile import profile_stages, stage_report


class HttpBenchmarkProfileTests(unittest.TestCase):
    def test_records_only_counts_and_elapsed_time_and_restores_after_failure(self):
        def original(value):
            if value == "synthetic failure":
                raise ValueError(value)
            return value

        target = SimpleNamespace(perform=original)
        with patch("http_benchmark_profile._STAGES", ((target, "perform", "sample"),)):
            with self.assertRaises(ValueError), profile_stages() as timings:
                self.assertEqual(target.perform("synthetic canary"), "synthetic canary")
                target.perform("synthetic failure")
            self.assertIs(target.perform, original)
        result = stage_report(timings)
        self.assertEqual(result["sample"]["calls"], 2)
        self.assertGreaterEqual(result["sample"]["total_ms"], 0)
        self.assertNotIn("synthetic", repr(result))
