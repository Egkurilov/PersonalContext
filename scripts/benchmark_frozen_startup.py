"""Measure a frozen app with a disposable synthetic metadata-only profile."""

import argparse
import hashlib
import json
import os
import platform
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from check_listeners import verify_listeners
from frozen_benchmark_profile import frozen_synthetic_profile


def require_free_port():
    with socket.socket() as check:
        check.bind(("127.0.0.1", 17890))


def measure(executable, profile):
    require_free_port()
    env = os.environ.copy()
    env["LOCALAPPDATA"] = str(profile)
    env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32")
    for name in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "NODE_PATH"):
        env.pop(name, None)
    opener = build_opener(ProxyHandler({}))
    started = time.monotonic()
    process = subprocess.Popen([str(executable)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        deadline = started + 30
        while time.monotonic() < deadline and process.poll() is None:
            try:
                with opener.open("http://127.0.0.1:17890/readyz", timeout=1) as response:
                    ready = response.read() == b'{"status":"ready"}'
            except OSError:
                time.sleep(0.025)
                continue
            if ready:
                elapsed = (time.monotonic() - started) * 1000
                verify_listeners(process.pid)
                break
        else:
            raise RuntimeError("Synthetic frozen server did not become ready")
        stop = subprocess.run([str(executable), "--shutdown"], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW, check=False)
        if stop.returncode != 0 or process.wait(timeout=10) != 0:
            raise RuntimeError("Synthetic application did not stop cleanly")
        return round(elapsed, 1)
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--live", type=int, default=10000)
    args = parser.parse_args()
    if sys.platform != "win32" or not 1 <= args.live <= 900000:
        parser.error("Windows and 1 to 900000 synthetic events required")
    executable = args.exe.resolve(strict=True)
    if not executable.is_file() or executable.suffix.lower() != ".exe":
        parser.error("Expected a frozen executable")
    require_free_port()
    with executable.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with frozen_synthetic_profile(args.live) as profile:
        elapsed = measure(executable, profile)
    print(json.dumps({"scope": "synthetic metadata-only frozen startup; not installed or release acceptance",
                      "initial_events": args.live, "readiness_ms": elapsed, "executable_sha256": digest,
                      "platform": platform.platform(), "logical_cpus": os.cpu_count(), "shutdown": "clean"}))


if __name__ == "__main__":
    main()
