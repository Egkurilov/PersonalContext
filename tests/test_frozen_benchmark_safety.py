"""Frozen benchmark must not accept another process's listener."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_frozen_startup as benchmark


class FakeProcess:
    pid = 12345

    def __init__(self):
        self.stopped = False
        self.terminated = False

    def poll(self):
        return 0 if self.stopped else None

    def wait(self, timeout):
        self.stopped = True
        return 0

    def terminate(self):
        self.terminated = True


class FrozenBenchmarkSafetyTests(unittest.TestCase):
    def test_listener_mismatch_terminates_only_launched_process(self):
        process, response = FakeProcess(), MagicMock()
        response.__enter__.return_value.read.return_value = b'{"status":"ready"}'
        opener = SimpleNamespace(open=lambda *_args, **_kwargs: response)
        with (patch.dict(benchmark.os.environ, {"SYSTEMROOT": "synthetic-system"}),
              patch.object(benchmark.socket, "socket"), patch.object(benchmark, "build_opener", return_value=opener),
              patch.object(benchmark.subprocess, "CREATE_NO_WINDOW", 0, create=True),
              patch.object(benchmark.subprocess, "Popen", return_value=process) as launch,
              patch.object(benchmark.subprocess, "run") as stop,
              patch.object(benchmark, "verify_listeners", side_effect=RuntimeError("wrong process")),
              self.assertRaisesRegex(RuntimeError, "wrong process")):
            benchmark.measure(Path("synthetic.exe"), Path("synthetic-profile"))
        self.assertTrue(process.terminated)
        stop.assert_not_called()
        self.assertEqual(launch.call_args.kwargs["env"]["LOCALAPPDATA"], "synthetic-profile")

    def test_success_uses_synthetic_environment_and_clean_shutdown(self):
        process, response = FakeProcess(), MagicMock()
        response.__enter__.return_value.read.return_value = b'{"status":"ready"}'
        opener = SimpleNamespace(open=lambda *_args, **_kwargs: response)
        with (patch.dict(benchmark.os.environ, {"SYSTEMROOT": "synthetic-system", "PYTHONPATH": "synthetic"}),
              patch.object(benchmark.socket, "socket"), patch.object(benchmark, "build_opener", return_value=opener),
              patch.object(benchmark.subprocess, "CREATE_NO_WINDOW", 0, create=True),
              patch.object(benchmark.subprocess, "Popen", return_value=process) as launch,
              patch.object(benchmark.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as stop,
              patch.object(benchmark, "verify_listeners") as verify):
            elapsed = benchmark.measure(Path("synthetic.exe"), Path("synthetic-profile"))
        self.assertGreaterEqual(elapsed, 0)
        self.assertFalse(process.terminated)
        verify.assert_called_once_with(process.pid)
        self.assertEqual(stop.call_args.args[0], ["synthetic.exe", "--shutdown"])
        self.assertEqual(launch.call_args.kwargs["env"]["LOCALAPPDATA"], "synthetic-profile")
        self.assertNotIn("PYTHONPATH", launch.call_args.kwargs["env"])
