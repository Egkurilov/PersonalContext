"""Synthetic end-to-end retry after a confirmed loopback overload."""

import json
import queue
import subprocess
import threading


def check_node_auto_retry(test, app, port, device, event):
    writer, release, started = app.state.scheduler.writer, threading.Event(), threading.Event()
    with writer.queue.mutex:
        old_capacity = writer.queue.maxsize
        writer.queue.maxsize = 1
    futures, process = [], None

    def block(_connection):
        started.set()
        if not release.wait(20):
            raise TimeoutError("synthetic queue timeout")

    payload = json.dumps({"port": port, "device": device["device_id"], "token": device["token"],
                          "event": event, "expectRetry": True})
    try:
        futures.append(writer.submit_future(block))
        test.assertTrue(started.wait(5))
        futures.append(writer.submit_future(lambda _connection: None))
        process = subprocess.Popen(["node", "tests/support_ingest_node_client.mjs"], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write(payload)
        process.stdin.close()
        process.stdin = None
        lines = queue.Queue(maxsize=1)
        reader = threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
        reader.start()
        test.assertEqual(lines.get(timeout=10), "overloaded\n")
        release.set()
        for future in futures:
            future.result(timeout=10)
        stdout, stderr = process.communicate(timeout=15)
        test.assertEqual(process.returncode, 0, stderr)
        test.assertEqual(json.loads(stdout), {"results": ["duplicate"], "codes": [None]})
        test.assertFalse(app.state.capture_latch.is_paused())
    finally:
        release.set()
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if process is not None:
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
        with writer.queue.mutex:
            writer.queue.maxsize = old_capacity
