"""Exercise the dormant queue against a synthetic loopback server."""

import json
import sqlite3
import subprocess
import uuid
from contextlib import closing


def check_queue_confirmation(test, port, path, device, original):
    event = original | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-confirm-accepted",
                        "payload": original["payload"] | {"url": "https://example.org/article"}}
    unknown = event | {"event_id": str(uuid.uuid4()), "source_event_key": "synthetic-confirm-unknown", "policy_version": 0}
    with closing(sqlite3.connect(path)) as connection:
        before = (connection.execute("SELECT count(*) FROM events").fetchone()[0],
                  connection.execute("SELECT count(*) FROM jobs").fetchone()[0])
    node = subprocess.run(["node", "tests/support_queue_socket_confirmation.mjs"],
                          input=json.dumps({"port": port, "device": device["device_id"], "token": device["token"],
                                            "events": [event, unknown]}),
                          capture_output=True, text=True, timeout=30, check=False)
    test.assertEqual(node.returncode, 0, node.stderr)
    test.assertEqual(json.loads(node.stdout), {"confirmed": 1, "unknown": 1, "requests": ["batch", "confirm"]})
    with closing(sqlite3.connect(path)) as connection:
        after = (connection.execute("SELECT count(*) FROM events").fetchone()[0],
                 connection.execute("SELECT count(*) FROM jobs").fetchone()[0])
    test.assertEqual(after, (before[0] + 1, before[1] + 1))
