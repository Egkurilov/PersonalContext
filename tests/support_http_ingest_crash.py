"""Synthetic child holds an HTTP response after the ingest transaction commits."""

import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from test_sources_http import CANDIDATE, ORIGIN
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext


def http_commit_then_wait(path, root, pipe, device, source):
    app = create_app(Path(path), deletion_root=Path(root))
    context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
    app.state.ingest_classifier = lambda _device, _origin, _body: context
    event = synthetic_event(device["device_id"], source)
    event.update(policy_version=4)

    @app.middleware("http")
    async def withhold(request, call_next):
        response = await call_next(request)
        if request.url.path == "/api/v1/ingest/batch" and response.status_code == 200:
            with closing(sqlite3.connect(path)) as connection:
                row = connection.execute("SELECT j.idempotency_key FROM events e JOIN jobs j ON j.idempotency_key=e.job_key "
                                         "WHERE e.event_id=?", (event["event_id"],)).fetchone()
            if row != ("event:" + event["event_id"],):
                pipe.send(("not-committed", None))
                return response
            pipe.send(("committed", event))
            await asyncio.Event().wait()
        return response

    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
        origin = {"Origin": ORIGIN}
        login = client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers=origin)
        owner = {**origin, "X-CSRF-Token": login.json()["csrf"]}
        policy = {"version": 3, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        response = client.patch("/api/v1/privacy/policy", headers=owner, json=policy)
        if response.status_code != 200 or response.json()["local_paused"]:
            pipe.send(("resume-failed", None))
            return
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event.update(started_at=stamp, observed_at=stamp)
        client.post("/api/v1/ingest/batch", json=[event], headers={
            "Authorization": "Bearer " + device["token"], "X-Device-Id": device["device_id"]})
