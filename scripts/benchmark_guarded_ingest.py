"""Measure protected synthetic batch delivery; not a LAN or release benchmark."""

import argparse
import asyncio
import json
import math
import os
import statistics
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from guarded_benchmark_seed import seed_events

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import test_device_capture_guard as fixture
from test_tls_file_acl import protect_fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.devices.pairing import enroll, issue_pairing
from personalcontext.ingest.deletion.binding import bind_journal
from personalcontext.ingest.deletion.guarded_batch import submit_journal_guarded_batch
from personalcontext.ingest.deletion.store import append_identity, initialize_store
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.filters.store import save_filters
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause


async def benchmark(live: int, markers: int, rounds: int) -> None:
    case = fixture.DeviceCaptureGuardTests(methodName="runTest")
    await case.asyncSetUp()
    try:
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"], prefix="pc-guarded-bench-") as temporary:
            root = Path(temporary) / "journal"
            root.mkdir()
            protect_fixture(root.parent, root)
            initialize_store(root)
            for stamp in (1011, 1012, 1013):
                code = await case.writer.submit(partial(issue_pairing, token=case.owner.token, csrf=case.owner.csrf,
                                                         mask=7, now=stamp))
                device = await case.writer.submit(partial(enroll, code=code, now=stamp))
                if device is None:
                    raise RuntimeError("Synthetic enrollment failed")
                case.devices.append(device)
            sources = [case.source]
            for device in case.devices[1:]:
                source = await case.writer.submit(partial(create_source, token=case.owner.token, csrf=case.owner.csrf,
                                                           device_id=device.device_id, kind="browser", now=1014))
                if source is None:
                    raise RuntimeError("Synthetic source failed")
                sources.append(source.source_id)
            await case.writer.submit(partial(save_filters, token=case.owner.token, csrf=case.owner.csrf, expected=1,
                                             rules=FilterRules(allowed_domains=frozenset({"example.org"})), now=1015))
            grant = PolicyDraft(False, 600, frozenset(sources), frozenset(), frozenset((s, "metadata") for s in sources))
            await case.writer.submit(partial(save_policy, token=case.owner.token, csrf=case.owner.csrf,
                                             expected_version=2, draft=grant, now=1016))
            for source in sources:
                await case.writer.submit(partial(set_source_pause, token=case.owner.token, csrf=case.owner.csrf,
                                                 source_id=source, expected_revision=1, paused=False, now=1017))
            bound = await case.writer.submit(partial(bind_journal, root=root, token=case.owner.token,
                                                     csrf=case.owner.csrf, now=1018))
            if not bound:
                raise RuntimeError("Synthetic journal binding failed")
            for index in range(markers):
                append_identity(root, str(uuid.uuid4()), str(uuid.uuid4()), f"synthetic-{index}")
            context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
            base = synthetic_event(case.devices[0].device_id, sources[0]) | {
                "started_at": "1970-01-01T00:17:00Z", "observed_at": "1970-01-01T00:17:00Z"}
            async def send(device, events, clock):
                started = time.perf_counter()
                result = await submit_journal_guarded_batch(case.writer, case.latch, device.token, device.device_id,
                    json.dumps(events).encode(), context, root=root, clock=clock)
                if result != ["accepted"] * len(events):
                    raise RuntimeError("Synthetic batch rejected")
                return (time.perf_counter() - started) * 1000
            started = time.monotonic()
            clock = lambda: datetime.fromtimestamp(1021 + time.monotonic() - started, UTC)
            await send(case.devices[0], [base], clock)
            await case.writer.submit(partial(seed_events, live=live, base_id=base["event_id"]))
            durations = []
            for round_number in range(rounds):
                batches = []
                for device, source in zip(case.devices, sources, strict=True):
                    event = base | {"device_id": device.device_id, "source_id": source}
                    batches.append((device, [event | {"event_id": str(uuid.uuid4()), "source_event_key": f"r{round_number}-{i}"}
                                             for i in range(100)]))
                durations.extend(await asyncio.gather(*(send(device, events, clock) for device, events in batches)))
            count = await case.writer.submit(lambda db: (db.execute("SELECT count(*) FROM events").fetchone()[0],
                                                          db.execute("SELECT count(*) FROM jobs").fetchone()[0]))
            if count != (live + rounds * 500, live + rounds * 500):
                raise RuntimeError("Synthetic ledger mismatch")
            ordered = sorted(durations)
            print(json.dumps({"scope": "synthetic guarded in-process; not HTTP, LAN, frozen or release",
                "live_before": live, "markers_before": markers, "batches": len(ordered),
                "median_ms": round(statistics.median(ordered), 1), "p95_ms": round(ordered[math.ceil(.95 * len(ordered))-1], 1),
                "max_ms": round(ordered[-1], 1)}))
    finally:
        await case.asyncTearDown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", type=int, default=10000)
    parser.add_argument("--markers", type=int, default=0)
    parser.add_argument("--rounds", type=int, default=20)
    args = parser.parse_args()
    if sys.platform != "win32" or not 1 <= args.live <= 900000 or not 0 <= args.markers <= 1000 or not 1 <= args.rounds <= 20:
        parser.error("Windows and bounded synthetic arguments required")
    asyncio.run(benchmark(args.live, args.markers, args.rounds))
