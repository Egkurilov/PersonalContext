"""Create and clean up a synthetic, consented ingestion profile."""

import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from guarded_benchmark_seed import seed_events

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import test_ingest_transport_enabled as fixture
from test_web_visit_ledger import synthetic_event


@contextmanager
def synthetic_profile(live):
    sample = fixture.IngestTransportEnabledTests(methodName="test_owner_consent_device_binding_duplicate_and_revoke")
    sample.setUp()
    closed = False
    try:
        sample.enable_synthetic()
        for _ in range(3):
            pairing = sample.client.post("/api/v1/devices/pairing-codes", json={"scopes": "ingest,config"},
                                         headers=sample.owner_headers)
            if pairing.status_code != 200:
                raise RuntimeError("Synthetic pairing failed")
            enrolled = sample.client.post("/api/v1/devices/enroll", json={"code": pairing.json()["code"]})
            if enrolled.status_code != 200:
                raise RuntimeError("Synthetic enrollment failed")
            sample.devices.append(enrolled.json())
        sources = []
        for device in sample.devices:
            response = sample.create(device)
            if response.status_code != 200:
                raise RuntimeError("Synthetic source failed")
            source = response.json()["source_id"]
            resumed = sample.client.patch(f"/api/v1/sources/{source}", json={"revision": 1, "paused": False},
                                          headers=sample.owner_headers)
            if resumed.status_code != 200:
                raise RuntimeError("Synthetic source failed")
            sources.append(source)
        filters = {"version": 1, "allowed_domains": ["example.org"], "denied_domains": [],
                   "allowed_apps": [], "denied_apps": []}
        if sample.client.patch("/api/v1/privacy/filters", json=filters, headers=sample.owner_headers).status_code != 200:
            raise RuntimeError("Synthetic filter failed")
        policy = {"version": 2, "paused": False, "ttl": 600, "allowed": sources, "denied": [],
                  "grants": [{"source": source, "scope": "metadata"} for source in sources]}
        if sample.client.patch("/api/v1/privacy/policy", json=policy, headers=sample.owner_headers).status_code != 200:
            raise RuntimeError("Synthetic policy failed")
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        event = synthetic_event(sample.devices[0]["device_id"], sources[0]) | {"started_at": now, "observed_at": now}
        response = sample.post(sample.devices[0], [event])
        if response.status_code != 200 or response.json() != {"results": ["accepted"], "codes": [None]}:
            raise RuntimeError("Synthetic seed event rejected")
        writer = sample.client.app.state.scheduler.writer
        sample.client.portal.call(partial(writer.submit, partial(seed_events, live=live, base_id=event["event_id"])))
        path, root = Path(sample.directory.name) / "context.db", sample.client.app.state.deletion_root
        sample.client.__exit__(None, None, None)
        closed = True
        yield path, root, sample.devices, sources
    finally:
        if not closed:
            sample.client.__exit__(None, None, None)
        sample.directory.cleanup()
        if hasattr(sample, "journal_directory"):
            sample.journal_directory.cleanup()
