"""Send only synthetic batches through a real local HTTP listener."""

import asyncio
import socket
import sqlite3
import sys
import threading
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import httpx
import uvicorn
from http_benchmark_timing import TimedApp, summary

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_sources_http import CANDIDATE, ORIGIN
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext


async def send_batches(port, devices, sources, rounds):
    timings = []
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers={"Host": "127.0.0.1:17890"},
                                 trust_env=False, timeout=60) as client:
        login = await client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers={"Origin": ORIGIN})
        if login.status_code != 200:
            raise RuntimeError("Synthetic login failed")
        owner = {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf"]}
        policy = {"version": 3, "paused": False, "ttl": 600, "allowed": sources, "denied": [],
                  "grants": [{"source": source, "scope": "metadata"} for source in sources]}
        if (await client.patch("/api/v1/privacy/policy", json=policy, headers=owner)).status_code != 200:
            raise RuntimeError("Synthetic policy failed")

        async def send(device, source, round_number):
            now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            base = synthetic_event(device["device_id"], source) | {"started_at": now, "observed_at": now, "policy_version": 4}
            events = [base | {"event_id": str(uuid.uuid4()), "source_event_key": f"http-{round_number}-{i}"}
                      for i in range(100)]
            headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]}
            started = time.perf_counter()
            response = await client.post("/api/v1/ingest/batch", json=events, headers=headers)
            timings.append((time.perf_counter() - started) * 1000)
            if response.status_code != 200 or response.json() != {"results": ["accepted"] * 100, "codes": [None] * 100}:
                raise RuntimeError("Synthetic HTTP batch rejected")

        for round_number in range(rounds):
            await asyncio.gather(*(send(device, source, round_number)
                                   for device, source in zip(devices, sources, strict=True)))
    return timings


def run_http(path, root, devices, sources, live, rounds):
    app = create_app(path, deletion_root=root)
    context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
    app.state.ingest_classifier = lambda *_args: context
    timed = TimedApp(app, rounds * 5)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(timed, log_level="critical", access_log=False, proxy_headers=False, ws="none"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    started = time.perf_counter()
    thread.start()
    try:
        deadline = time.monotonic() + 120
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        if not server.started:
            raise RuntimeError("Synthetic server failed to start")
        startup_ms = (time.perf_counter() - started) * 1000
        client_times = asyncio.run(send_batches(port, devices, sources, rounds))
        if not timed.ready.wait(5):
            raise RuntimeError("Synthetic server measurements incomplete")
        with closing(sqlite3.connect(path)) as connection:
            counts = tuple(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("events", "jobs"))
        expected = live + rounds * 500
        if counts != (expected, expected) or len(timed.samples) != rounds * 5:
            raise RuntimeError("Synthetic benchmark counts do not match")
        return {"scope": "synthetic loopback ASGI; not LAN, frozen or release", "initial_events": live,
                "events": counts[0], "jobs": counts[1], "batches": len(client_times), "startup_ms": round(startup_ms, 1),
                "client": summary(client_times), "asgi": summary(timed.samples)}
    finally:
        server.should_exit = True
        thread.join(20)
        listener.close()
        if thread.is_alive():
            raise RuntimeError("Synthetic server failed to stop")
