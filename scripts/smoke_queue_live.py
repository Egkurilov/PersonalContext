"""Synthetic Edge queue, isolated real server and origin-bound test device."""

import importlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import httpx
import uvicorn
from smoke_extension_edge import EDGE, OPENSSL, ORIGIN, prepare_extension

from personalcontext.app import create_app
from personalcontext.privacy.sanitizer.rules import SanitizerContext


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    require(EDGE.is_file() and OPENSSL.is_file() and sys.platform == "win32", "Windows Edge and OpenSSL required")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
    fixture = importlib.import_module("test_ingest_transport_enabled")
    synthetic_event = importlib.import_module("test_web_visit_ledger").synthetic_event
    sample = fixture.IngestTransportEnabledTests(methodName="test_owner_consent_device_binding_duplicate_and_revoke")
    sample.setUp()
    server = thread = None
    closed = False
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        sample.enable_synthetic()
        with tempfile.TemporaryDirectory(prefix="personalcontext-queue-live-synthetic-") as temporary:
            root = Path(temporary)
            extension, extension_id = prepare_extension(root)
            manifest = extension / "manifest.json"
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["background"] = {"service_worker": "synthetic-worker.js", "type": "module"}
            manifest.write_text(json.dumps(data), encoding="utf-8")
            (extension / "synthetic.html").write_text("<!doctype html><title>Synthetic queue test</title>", encoding="utf-8")
            bundle = subprocess.run(["node", "frontend/node_modules/esbuild/bin/esbuild", "scripts/synthetic_queue_live_worker.ts",
                                     "--bundle", "--format=esm", "--platform=browser", f"--outfile={extension / 'synthetic-worker.js'}"],
                                    capture_output=True, text=True, timeout=30, check=False, creationflags=flags)
            require(bundle.returncode == 0, "Synthetic worker compilation failed")
            origin = "chrome-extension://" + extension_id
            issued = sample.client.post("/api/v1/devices/pairing-codes/extension", headers=sample.owner_headers,
                                        json={"scopes": "ingest", "origin": origin})
            require(issued.status_code == 200, "Synthetic pairing code unavailable")
            enrolled = sample.client.post("/api/v1/devices/enroll", headers={"Origin": origin}, json={"code": issued.json()["code"]})
            require(enrolled.status_code == 200, "Synthetic enrollment failed")
            device = enrolled.json()
            source = sample.create(device).json()["source_id"]
            filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [], "allowed_apps": [], "denied_apps": []}
            require(sample.client.patch("/api/v1/privacy/filters", json=filters, headers=sample.owner_headers).status_code == 200, "Filters failed")
            require(sample.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False}, headers=sample.owner_headers).status_code == 200, "Source failed")
            database, journal = Path(sample.directory.name) / "context.db", sample.client.app.state.deletion_root
            sample.client.__exit__(None, None, None)
            closed = True
            app = create_app(database, deletion_root=journal)
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
            app.state.ingest_classifier = lambda *_args: context
            server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False, proxy_headers=False, ws="none"))
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                listener.bind(("127.0.0.1", 17890))
                listener.listen(32)
                thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
                thread.start()
                deadline = time.monotonic() + 20
                while not server.started and thread.is_alive() and time.monotonic() < deadline:
                    time.sleep(0.05)
                require(server.started, "Synthetic server did not start")
                with httpx.Client(base_url=ORIGIN, headers={"Origin": ORIGIN}, trust_env=False, timeout=15) as client:
                    login = client.post("/api/v1/auth/login", json={"password": "synthetic sources owner"})
                    require(login.status_code == 200, "Synthetic login failed")
                    policy = {"version": 2, "paused": False, "ttl": 600, "allowed": [source], "denied": [],
                              "grants": [{"source": source, "scope": "metadata"}]}
                    require(client.patch("/api/v1/privacy/policy", json=policy, headers={"X-CSRF-Token": login.json()["csrf"]}).status_code == 200, "Policy failed")
                now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
                event = synthetic_event(device["device_id"], source) | {"started_at": now, "observed_at": now, "policy_version": 3}
                unknown = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-unknown", "policy_version": 0}
                payload = {"executable": str(EDGE), "extension": str(extension), "profile": str(root / "profile"), "extensionId": extension_id,
                           "fixture": {"device": device["device_id"], "token": device["token"], "events": [event, unknown]}}
                result = subprocess.run(["node", "scripts/synthetic_queue_edge.mjs"], input=json.dumps(payload),
                                        capture_output=True, text=True, timeout=160, check=False, creationflags=flags)
                require(result.returncode == 0 and result.stdout == "Synthetic Edge queue lifecycle passed\n",
                        "Synthetic Edge lifecycle failed: " + result.stderr[-700:])
                with closing(sqlite3.connect(database)) as connection:
                    require(connection.execute("SELECT event_id FROM events").fetchall() == [(event["event_id"],)], "Unexpected event identity")
                    require(connection.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1, "Unexpected job count")
                server.should_exit = True
                thread.join(15)
                require(not thread.is_alive(), "Synthetic server failed to stop")
        print("Synthetic Edge queue and real loopback server passed")
    finally:
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(15)
        if not closed:
            sample.client.__exit__(None, None, None)
        sample.directory.cleanup()
        if hasattr(sample, "journal_directory"):
            sample.journal_directory.cleanup()


if __name__ == "__main__":
    main()
