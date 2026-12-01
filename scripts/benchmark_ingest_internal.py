"""Synthetic in-process benchmark; this is not the frozen/LAN release gate."""

import asyncio
import json
import math
import statistics
import sys
import time
import uuid
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import test_device_capture_guard as fixture
from test_web_visit_ledger import synthetic_event

from personalcontext.devices.pairing import enroll, issue_pairing
from personalcontext.ingest.visit.batch import submit_visit_batch
from personalcontext.privacy.filters.rules import FilterRules
from personalcontext.privacy.filters.store import save_filters
from personalcontext.privacy.policy_store import PolicyDraft, save_policy
from personalcontext.privacy.sanitizer.rules import SanitizerContext
from personalcontext.sources.registry import create_source, set_source_pause

_ROUNDS = 20


async def benchmark() -> None:
    case = fixture.DeviceCaptureGuardTests(methodName="runTest")
    await case.asyncSetUp()
    try:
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
                raise RuntimeError("Synthetic source creation failed")
            sources.append(source.source_id)
        await case.writer.submit(partial(save_filters, token=case.owner.token, csrf=case.owner.csrf, expected=1,
                                         rules=FilterRules(allowed_domains=frozenset({"example.org"})), now=1015))
        grant = PolicyDraft(False, 600, frozenset(sources), frozenset(), frozenset((s, "metadata") for s in sources))
        await case.writer.submit(partial(save_policy, token=case.owner.token, csrf=case.owner.csrf,
                                         expected_version=2, draft=grant, now=1016))
        for source in sources:
            await case.writer.submit(partial(set_source_pause, token=case.owner.token, csrf=case.owner.csrf,
                                             source_id=source, expected_revision=1, paused=False, now=1017))
        context = SanitizerContext(allowed_domains=frozenset({"example.org"}), private=False, sensitivity="ordinary")
        start_clock = time.monotonic()
        durations: list[float] = []
        for round_number in range(_ROUNDS):
            batches = []
            for device, source in zip(case.devices, sources, strict=True):
                base = synthetic_event(device.device_id, source) | {
                    "started_at": "1970-01-01T00:17:00Z", "observed_at": "1970-01-01T00:17:00Z"}
                events = [base | {"event_id": str(uuid.uuid4()), "source_event_key": f"r{round_number}-{n}"}
                          for n in range(100)]
                batches.append((device, json.dumps(events).encode()))

            async def send(device, raw):
                started = time.perf_counter()
                result = await submit_visit_batch(case.writer, case.latch, device.token, device.device_id, raw, context,
                    clock=lambda: datetime.fromtimestamp(1021 + time.monotonic() - start_clock, UTC))
                if result.count("accepted") != 100:
                    raise RuntimeError("Synthetic batch rejected")
                return (time.perf_counter() - started) * 1000

            durations.extend(await asyncio.gather(*(send(device, raw) for device, raw in batches)))
        counts = await case.writer.submit(lambda c: (c.execute("SELECT count(*) FROM events").fetchone()[0],
                                                      c.execute("SELECT count(*) FROM jobs").fetchone()[0]))
        expected = _ROUNDS * 500
        if counts != (expected, expected):
            raise RuntimeError("Synthetic ledger/outbox count mismatch")
        ordered = sorted(durations)
        report = {"scope": "internal synthetic; not HTTP, LAN or frozen", "rounds": _ROUNDS,
                  "batches": len(ordered), "events": expected,
                  "min_ms": round(ordered[0], 1), "median_ms": round(statistics.median(ordered), 1),
                  "p95_ms": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 1), "max_ms": round(ordered[-1], 1)}
        print(json.dumps(report))
    finally:
        await case.asyncTearDown()


if __name__ == "__main__":
    asyncio.run(benchmark())
