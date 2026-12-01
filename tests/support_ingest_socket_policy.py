"""Additional consent-denial checks for the synthetic loopback test."""

import asyncio
import time
import uuid
from datetime import UTC, datetime


def check_denial_and_expiry(test, app, client, owner, source, device, event, classified):
    before = len(classified)
    policy = {"version": 3, "paused": False, "ttl": 600, "allowed": [source], "denied": [source],
              "grants": [{"source": source, "scope": "metadata"}]}
    response = client.patch("/api/v1/privacy/policy", json=policy, headers=owner)
    test.assertEqual(response.status_code, 200)
    test.assertFalse(response.json()["local_paused"])
    stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    fresh = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-denied",
                     "policy_version": 4, "started_at": stamp, "observed_at": stamp}
    response = client.post("/api/v1/ingest/batch", json=[fresh], headers=device)
    test.assertEqual(response.status_code, 200)
    test.assertEqual(response.json()["results"], ["rejected"])
    test.assertEqual(len(classified), before)

    def expire(connection):
        now = int(time.time())
        connection.execute("UPDATE capture_policy SET issued_at=?,expires_at=? WHERE singleton=1", (now - 3, now - 1))

    future = asyncio.run_coroutine_threadsafe(app.state.scheduler.writer.submit(expire), app.state.loop)
    future.result(timeout=10)
    response = client.post("/api/v1/ingest/batch", json=[fresh], headers=device)
    test.assertEqual(response.status_code, 403)
    test.assertTrue(app.state.capture_latch.is_paused())
    test.assertEqual(len(classified), before)
