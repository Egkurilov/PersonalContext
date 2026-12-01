"""Run an isolated synthetic app and withhold a committed socket response."""

import asyncio
import socket
import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import httpx
import uvicorn
from test_sources_http import CANDIDATE, ORIGIN
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext


def socket_commit_server(path, root, pipe, device, source, retry_event=None):
    app = create_app(Path(path), deletion_root=Path(root))
    context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
    app.state.ingest_classifier = lambda _device, _origin, _body: context
    event = retry_event if retry_event is not None else synthetic_event(device["device_id"], source)

    @app.middleware("http")
    async def withhold(request, call_next):
        response = await call_next(request)
        if retry_event is None and request.url.path == "/api/v1/ingest/batch" and response.status_code == 200:
            with closing(sqlite3.connect(path)) as db:
                row = db.execute("SELECT j.idempotency_key FROM events e JOIN jobs j ON j.idempotency_key=e.job_key "
                                 "WHERE e.event_id=?", (event["event_id"],)).fetchone()
            pipe.send("committed" if row == ("event:" + event["event_id"],) else "not-committed")
            await asyncio.Event().wait()
        return response

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", lifespan="on"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 20
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        if not server.started:
            pipe.send(("startup-failed", None, None))
            return
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Host": "127.0.0.1:17890"}, timeout=10,
                          trust_env=False) as client:
            origin = {"Origin": ORIGIN}
            login = client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers=origin)
            owner = {**origin, "X-CSRF-Token": login.json()["csrf"]}
            if not app.state.capture_latch.is_paused():
                pipe.send(("not-paused", None, None))
                return
            policy = {"version": 4 if retry_event is not None else 3, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                      "grants": [{"source": source, "scope": "metadata"}]}
            response = client.patch("/api/v1/privacy/policy", headers=owner, json=policy)
            if response.status_code != 200 or response.json()["local_paused"]:
                pipe.send(("resume-failed", None, None))
                return
        if retry_event is None:
            stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            event.update(policy_version=4, started_at=stamp, observed_at=stamp)
        pipe.send(("ready", port, event))
        pipe.recv()
        server.should_exit = True
        thread.join(10)
