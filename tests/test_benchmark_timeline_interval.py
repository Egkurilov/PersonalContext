"""The scale benchmark emits only verified aggregate synthetic results."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


class IntervalBenchmarkTests(unittest.TestCase):
    def test_small_input_reports_checked_aggregate_without_device_names(self):
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, "scripts/benchmark_timeline_interval.py", "--events", "12"],
                             cwd=root, capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual((result["events"], result["devices"], result["wall_ms"]), (12, 3, 4000))
        self.assertEqual(result["device_active_ms"], 12_000)
        self.assertTrue(result["concurrent"])
        self.assertGreater(result["python_peak_mib"], 0)
        self.assertNotIn("synthetic-", run.stdout)

    def test_out_of_bounds_input_is_rejected(self):
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, "scripts/benchmark_timeline_interval.py", "--events", "900001"],
                             cwd=root, capture_output=True, text=True, timeout=30, check=False)
        self.assertNotEqual(run.returncode, 0)

    def test_exact_decimal_offset_preserves_verified_totals(self):
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, "scripts/benchmark_timeline_interval.py", "--events", "12",
                              "--fraction-digits", "104"], cwd=root, capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual((report["fraction_digits"], report["wall_ms"], report["device_active_ms"]), (104, 4000, 12000))
