"""Subprocess helper for synthetic full-app lifespan crash tests."""

import asyncio
import json
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_sources_http import CANDIDATE, ORIGIN
from test_web_visit_ledger import synthetic_event

from personalcontext.app import create_app
from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.jobs import repository
from personalcontext.privacy.sanitizer.rules import SanitizerContext


def commit_then_wait(path, pipe, device, source):
    app = create_app(Path(path))
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client:
        origin = {"Origin": ORIGIN}
        login = client.post("/api/v1/auth/login", json={"password": CANDIDATE}, headers=origin)
        if login.status_code != 200:
            pipe.send(("login-failed", None))
            return
        owner = {**origin, "X-CSRF-Token": login.json()["csrf"]}
        policy = {"version": 3, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                  "grants": [{"source": source, "scope": "metadata"}]}
        response = client.patch("/api/v1/privacy/policy", headers=owner, json=policy)
        if response.status_code != 200 or response.json()["local_paused"]:
            pipe.send(("resume-failed", None))
            return
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event = synthetic_event(device["device_id"], source)
        event.update(policy_version=4, started_at=stamp, observed_at=stamp)
        raw = json.dumps([event]).encode()
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        result = client.portal.call(partial(submit_visit_batch, app.state.scheduler.writer, app.state.capture_latch,
                                            device["token"], device["device_id"], raw, context))
        if result != ["accepted"]:
            pipe.send(("commit-failed", None))
            return
        # Marker is test instrumentation; the client acknowledgement is withheld.
        pipe.send(("committed", raw))
        pipe.recv()


def lease_then_wait(path, pipe):
    app = create_app(Path(path))
    claim = repository.claim

    def short_lease(connection, kinds, lease_seconds):
        return claim(connection, kinds, 5)

    async def handler(_key):
        pipe.send("leased")
        await asyncio.Event().wait()

    with (patch.object(repository, "claim", side_effect=short_lease),
          TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 1000)) as client):
        async def register():
            app.state.scheduler.handlers["synthetic.lease"] = handler
            await app.state.scheduler.enqueue("synthetic.lease", "synthetic-lease-job")

        client.portal.call(register)
        pipe.recv()
