"""The provenance benchmark validates its synthetic aggregate report."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


class SegmentBenchmarkTests(unittest.TestCase):
    def test_synthetic_counts_are_checked_without_reporting_event_ids(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, "scripts/benchmark_timeline_segments.py", "--events", "12"],
                                cwd=root, capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report["events"], report["devices"], report["slices"]), (12, 3, 21))
        self.assertEqual(report["references"], 48)
        self.assertEqual(report["device_duration_ms"], 1_440_000)
        self.assertGreater(report["python_peak_mib"], 0)
        self.assertNotIn("synthetic-", result.stdout)
        self.assertNotIn("00000000-", result.stdout)

    def test_invalid_size_is_rejected(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, "scripts/benchmark_timeline_segments.py", "--events", "100001"],
                                cwd=root, capture_output=True, text=True, timeout=30, check=False)
        self.assertNotEqual(result.returncode, 0)

    def test_exact_decimal_offset_keeps_evidence_counts(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, "scripts/benchmark_timeline_segments.py", "--events", "12",
                                 "--fraction-digits", "104"], cwd=root, capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report["fraction_digits"], report["slices"], report["references"]), (104, 21, 48))
