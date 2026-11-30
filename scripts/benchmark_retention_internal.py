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

from personalcontext.ingest.deletion.expire_batch import expire_batch
from personalcontext.ingest.deletion.store import load_store


async def measure(live: int, batch: int) -> None:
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
                              "total_seconds": round(sum(durations), 3), "logical_cpus": os.cpu_count()}))
    finally:
        await case.asyncTearDown()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=int, default=10000)
    parser.add_argument("--batch", type=int, choices=(100, 400), default=400)
    args = parser.parse_args()
    if sys.platform != "win32" or not 0 <= args.live <= 900000:
        parser.error("Windows and 0..900000 synthetic live rows are required")
    asyncio.run(measure(args.live, args.batch))


if __name__ == "__main__":
    main()
