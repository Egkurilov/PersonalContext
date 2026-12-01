"""Measure protected expiry on a temporary synthetic profile, not the release gate."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
import uuid
from functools import partial
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_deletion_expire_batch import ExpireBatchTests

from personalcontext.ingest.deletion.automatic import run_automatic_expiry
from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.store import load_store
from personalcontext.jobs.status_writer import status_authorization


async def staged(case: ExpireBatchTests, root: Path) -> tuple[float, float, int]:
    delays: list[float] = []
    with (patch("personalcontext.ingest.deletion.automatic._wall_seconds", side_effect=[1999, 2059]),
          patch("personalcontext.ingest.deletion.retention_clock._monotonic_seconds", side_effect=[1000, 1060, 1060]),
          patch("personalcontext.jobs.status_writer._now", return_value=1018)):
        if await run_automatic_expiry(case.writer, root=root, latch=case.latch):
            raise RuntimeError("Synthetic clock warmup failed")
        start = time.perf_counter()
        task = asyncio.create_task(run_automatic_expiry(case.writer, root=root, latch=case.latch))
        while not task.done():
            t0 = time.perf_counter()
            if await case.writer.submit(partial(status_authorization, token=case.owner.token)) != (True, False):
                raise RuntimeError("Synthetic status authorization failed")
            delays.append(time.perf_counter() - t0)
            await asyncio.sleep(0.1)
        if not await task:
            raise RuntimeError("Synthetic staged pass did not fill the batch")
        return time.perf_counter() - start, max(delays, default=0), len(delays)


async def measure(live: int, batch: int, use_staged: bool = False) -> None:
    case = ExpireBatchTests("runTest")
    await case.asyncSetUp()
    try:
        with tempfile.TemporaryDirectory(dir=os.environ["LOCALAPPDATA"]) as directory:
            root = Path(directory) / "journal"
            first = await case.setup_journal_and_events(root)

            def insert(connection):
                for index in range(live + 399):
                    event = str(uuid.uuid4())
                    job = "event:" + event
                    connection.execute("INSERT INTO jobs(idempotency_key,kind,status) VALUES (?,?,'pending')",
                                       (job, "event.normalize.v1"))
                    connection.execute("INSERT INTO events(event_id,device_id,source_id,source_event_key,body_hash,"
                        "schema_version,kind,started_at,ended_at,duration_ms,observed_at,timezone,granularity,quality,"
                        "policy_version,consent_scope,payload_json,provenance_json,received_at,expires_at,job_key) "
                        "SELECT ?,device_id,source_id,?,body_hash,schema_version,kind,started_at,ended_at,duration_ms,"
                        "observed_at,timezone,granularity,quality,policy_version,consent_scope,payload_json,"
                        "provenance_json,received_at,?,? FROM events WHERE event_id=?",
                        (event, f"benchmark-{index}", 2000 if index < 399 else 999999, job, first["event_id"]))

            await case.writer.submit(insert)
            durations, removed = [], 0
            max_delay, samples = 0.0, 0
            if use_staged:
                elapsed, max_delay, samples = await staged(case, root)
                durations, removed = [round(elapsed, 3)], 400
            else:
                with patch("personalcontext.ingest.deletion.expire_batch.MAX_BATCH", batch):
                    for _ in range(400 // batch):
                        start = time.perf_counter()
                        removed += await case.writer.submit(partial(expire_batch, root=root, latch=case.latch, now=2000))
                        durations.append(round(time.perf_counter() - start, 3))
            if (removed != 400 or await case.counts() != (live + 1, live + 1)
                    or len(load_store(root)[0]) != 400):
                raise RuntimeError("Synthetic retention count mismatch")
            print(json.dumps({"scope": "synthetic in-process; not release, LAN or frozen", "live_events": live + 1,
                              "expired_events": 400, "batch_size": batch, "pass_seconds": durations,
                              "total_seconds": round(sum(durations), 3), "logical_cpus": os.cpu_count(),
                              "staged": use_staged, "writer_max_seconds": round(max_delay, 3), "writer_samples": samples}))
    finally:
        await case.asyncTearDown()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=int, default=10000)
    parser.add_argument("--batch", type=int, choices=(100, 400), default=400)
    parser.add_argument("--staged", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32" or not 0 <= args.live <= 900000 or (args.staged and args.batch != 400):
        parser.error("Windows and 0..900000 synthetic live rows are required")
    asyncio.run(measure(args.live, args.batch, args.staged))


if __name__ == "__main__":
    main()
