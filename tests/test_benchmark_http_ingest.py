"""The local synthetic HTTP benchmark reports only verified aggregate metrics."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.http_benchmark_timing import TimedApp


class TimingTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_completed_successful_ingest_is_measured(self):
        async def send(_message):
            pass

        async def ok(_scope, _receive, observed):
            await observed({"type": "http.response.start", "status": 200})

        async def fail(_scope, _receive, observed):
            await observed({"type": "http.response.start", "status": 200})
            raise RuntimeError("synthetic")

        scope = {"type": "http", "path": "/api/v1/ingest/batch"}
        failed = TimedApp(fail, 1)
        with self.assertRaises(RuntimeError):
            await failed(scope, None, send)
        self.assertEqual(failed.samples, [])
        measured = TimedApp(ok, 1)
        await measured({"type": "http", "path": "/healthz"}, None, send)
        self.assertFalse(measured.ready.is_set())
        await measured(scope, None, send)
        self.assertTrue(measured.ready.is_set())
        self.assertEqual(len(measured.samples), 1)


@unittest.skipUnless(sys.platform == "win32", "Windows journal protection is required")
class HttpIngestBenchmarkTests(unittest.TestCase):
    def test_small_profile_returns_aggregate_timings_and_verified_counts(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, "scripts/benchmark_http_ingest.py", "--live", "3", "--rounds", "1"],
                                cwd=root, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout.strip())
        self.assertEqual((report["events"], report["jobs"], report["batches"]), (503, 503, 5))
        self.assertGreater(report["startup_ms"], 0)
        self.assertEqual((report["client"]["samples"], report["asgi"]["samples"]), (5, 5))
        for field in ("client", "asgi"):
            self.assertGreater(report[field]["p95_ms"], 0)
        self.assertNotIn("example.org", result.stdout)
        self.assertNotIn("token", result.stdout.lower())
