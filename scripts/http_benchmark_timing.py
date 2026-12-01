"""Collect only aggregate durations for completed successful ingest requests."""

import math
import statistics
import threading
import time


class TimedApp:
    def __init__(self, app, expected):
        self.app, self.expected, self.samples = app, expected, []
        self.ready = threading.Event()

    async def __call__(self, scope, receive, send):
        measured = scope.get("type") == "http" and scope.get("path") == "/api/v1/ingest/batch"
        started = time.perf_counter()
        status = None
        completed = False

        async def observed(message):
            nonlocal status
            if measured and message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, observed)
            completed = True
        finally:
            if measured and completed and status == 200:
                self.samples.append((time.perf_counter() - started) * 1000)
                if len(self.samples) >= self.expected:
                    self.ready.set()


def summary(values):
    ordered = sorted(values)
    if not ordered:
        raise RuntimeError("No synthetic measurements")
    return {"samples": len(ordered), "median_ms": round(statistics.median(ordered), 1),
            "p95_ms": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 1), "max_ms": round(ordered[-1], 1)}
