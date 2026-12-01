"""Exercise the TypeScript client's overload result over real loopback HTTP."""

import asyncio
import json
import subprocess
import threading
from unittest.mock import patch

from support_ingest_socket_retry import check_node_auto_retry


def wait_for_idle(app):
    scheduler, waiting = app.state.scheduler, threading.Event()
    original = scheduler.stopping.wait
    async def observe():
        waiting.set()
        return await original()
    async def arm():
        scheduler.poll_interval = 60
        guard = patch.object(scheduler.stopping, "wait", side_effect=observe)
        guard.start()
        return guard
    guard = asyncio.run_coroutine_threadsafe(arm(), app.state.loop).result(timeout=5)
    try:
        if not waiting.wait(10):
            raise TimeoutError("synthetic scheduler did not become idle")
    finally:
        guard.stop()


def check_node_overload(test, app, port, device, event):
    scheduler, release, started = app.state.scheduler, threading.Event(), threading.Event()
    writer = scheduler.writer
    wait_for_idle(app)
    with writer.queue.mutex:
        old_capacity = writer.queue.maxsize
        writer.queue.maxsize = 1
    futures = []

    def block(_connection):
        started.set()
        if not release.wait(20):
            raise TimeoutError("synthetic queue timeout")

    payload = json.dumps({"port": port, "device": device["device_id"], "token": device["token"],
                          "event": event, "expectError": True})
    try:
        futures.append(writer.submit_future(block))
        test.assertTrue(started.wait(5))
        futures.append(writer.submit_future(lambda _connection: None))
        node = subprocess.run(["node", "tests/support_ingest_node_client.mjs"], input=payload,
                              capture_output=True, text=True, timeout=15, check=False)
        test.assertEqual(node.returncode, 0, node.stderr)
        test.assertEqual(json.loads(node.stdout), {"kind": "retryable", "delivery": "unknown", "status": 503,
                                                  "retryAfter": {"kind": "delay", "seconds": 1}})
        test.assertFalse(app.state.capture_latch.is_paused())
    finally:
        release.set()
        try:
            for future in futures:
                future.result(timeout=10)
        finally:
            with writer.queue.mutex:
                writer.queue.maxsize = old_capacity
    payload = json.dumps({"port": port, "device": device["device_id"], "token": device["token"], "event": event})
    node = subprocess.run(["node", "tests/support_ingest_node_client.mjs"], input=payload,
                          capture_output=True, text=True, timeout=15, check=False)
    test.assertEqual(node.returncode, 0, node.stderr)
    test.assertEqual(json.loads(node.stdout), {"results": ["duplicate"], "codes": [None]})
    check_node_auto_retry(test, app, port, device, event)
