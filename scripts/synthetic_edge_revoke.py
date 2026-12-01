"""Coordinate one explicit revocation during a synthetic Edge test."""

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx


def run_edge(test: dict[str, str], client: httpx.Client, csrf: str) -> None:
    profile = Path(test["profile"])
    process = subprocess.Popen(["node", "scripts/synthetic_edge_pairing.mjs"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    try:
        assert process.stdin is not None
        process.stdin.write(json.dumps(test))
        process.stdin.close()
        deadline = time.monotonic() + 60
        while not (profile / "synthetic-ready").is_file() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        if not (profile / "synthetic-ready").is_file():
            details = process.stderr.read()[-500:] if process.poll() is not None and process.stderr is not None else "timeout"
            raise RuntimeError("Synthetic Edge did not reach revocation: " + details)
        response = client.get("/api/v1/devices")
        response.raise_for_status()
        devices: Any = response.json().get("devices")
        if not isinstance(devices, list) or len(devices) != 1 or devices[0]["revoked"]:
            raise RuntimeError("Synthetic device state unavailable")
        result = client.post(f"/api/v1/devices/{devices[0]['device_id']}/revoke", headers={"X-CSRF-Token": csrf})
        if result.status_code != 204:
            raise RuntimeError("Synthetic revocation failed")
        confirmed = client.get("/api/v1/devices")
        if confirmed.status_code != 200 or confirmed.json().get("devices", [{}])[0].get("revoked") is not True:
            raise RuntimeError("Synthetic revocation not confirmed")
        (profile / "synthetic-revoked").write_text("revoked", encoding="utf-8")
        process.wait(timeout=40)
        assert process.stdout is not None and process.stderr is not None
        output, error = process.stdout.read(), process.stderr.read()
        if process.returncode or output != "Synthetic Edge pairing and heartbeat passed\n":
            raise RuntimeError("Synthetic Edge pairing failed: " + error[-500:])
    finally:
        if process.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                process.kill()
            process.wait(timeout=10)


def run_self(test: dict[str, str], client: httpx.Client) -> None:
    result = subprocess.run(["node", "scripts/synthetic_edge_pairing.mjs"], input=json.dumps(test),
                            text=True, capture_output=True, timeout=70, check=False,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if result.returncode or result.stdout != "Synthetic Edge pairing and heartbeat passed\n":
        raise RuntimeError("Synthetic Edge self revocation failed: " + result.stderr[-500:])
    response = client.get("/api/v1/devices")
    devices = response.json().get("devices") if response.status_code == 200 else None
    if not isinstance(devices, list) or len(devices) != 2 or not all(item.get("revoked") is True for item in devices):
        raise RuntimeError("Synthetic self revocation not confirmed by owner")
