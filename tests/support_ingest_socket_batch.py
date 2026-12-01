"""Synthetic concurrent delivery over independent loopback HTTP connections."""

import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
from support_ingest_socket_confirmation import check_queue_confirmation
from support_ingest_socket_overload import check_node_overload
from support_ingest_socket_timeout import check_slow_body as check_socket_timeout

__all__ = ["check_hundred_retries", "check_socket_timeout"]


def check_hundred_retries(test, port, path, device, event, app, enrolled):
    check_queue_confirmation(test, port, path, enrolled, event)
    check_node_overload(test, app, port, enrolled, event)
    events = [event | {"event_id": str(uuid.uuid4()), "source_event_key": f"socket-batch-{index}"}
              for index in range(100)]
    barrier = threading.Barrier(2, timeout=15)

    def send():
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Host": "127.0.0.1:17890"},
                          trust_env=False, timeout=30) as client:
            barrier.wait()
            response = client.post("/api/v1/ingest/batch", json=events, headers=device)
            test.assertEqual(response.status_code, 200)
            test.assertNotIn("synthetic-pass", response.text)
            return response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = [future.result(timeout=45) for future in (pool.submit(send), pool.submit(send))]
    results = [first, second]
    test.assertEqual(results.count({"results": ["accepted"] * 100, "codes": [None] * 100}), 1)
    test.assertEqual(results.count({"results": ["duplicate"] * 100, "codes": [None] * 100}), 1)
    conflict = events[0] | {"payload": events[0]["payload"] | {"title": "Synthetic conflict"}}
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Host": "127.0.0.1:17890"},
                      trust_env=False, timeout=30) as client:
        response = client.post("/api/v1/ingest/batch", json=[conflict], headers=device)
        test.assertEqual(response.status_code, 200)
        test.assertNotIn("synthetic-pass", response.text)
        test.assertEqual(response.json(), {"results": ["conflict"], "codes": ["identity_conflict"]})
    with closing(sqlite3.connect(path)) as connection:
        test.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        test.assertEqual(connection.execute("SELECT count(*) FROM events").fetchone()[0], 102)
        test.assertEqual(connection.execute("SELECT count(*) FROM jobs").fetchone()[0], 102)
        test.assertEqual(connection.execute("SELECT count(*) FROM events e JOIN jobs j ON e.job_key=j.idempotency_key "
                                           "WHERE j.kind='event.normalize.v1'").fetchone()[0], 102)
        rows = connection.execute("SELECT event_id,job_key FROM events WHERE source_id=? "
                                  "AND source_event_key LIKE 'socket-batch-%'", (event["source_id"],)).fetchall()
        test.assertEqual(set(rows), {(item["event_id"], "event:" + item["event_id"]) for item in events})
