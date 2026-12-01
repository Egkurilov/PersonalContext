"""Aggregate synthetic ingest stage timings without retaining event data."""

import threading
import time
from contextlib import contextmanager
from unittest.mock import patch

from personalcontext.ingest.deletion import gate
from personalcontext.ingest.transport import prefilter
from personalcontext.ingest.visit import batch

_STAGES = (
    (gate, "available_slots", "capacity"),
    (prefilter, "device_policy_allows", "prefilter_authorization"),
    (batch, "device_policy_allows", "commit_authorization"),
    (prefilter, "sanitize_candidate", "prefilter_sanitize"),
    (batch, "_record", "record"),
    (prefilter, "_prepare_locked", "prefilter_total"),
)


@contextmanager
def profile_stages():
    from contextlib import ExitStack

    totals: dict[str, list[int]] = {}
    lock = threading.Lock()
    with ExitStack() as stack:
        for module, attribute, label in _STAGES:
            original = getattr(module, attribute)

            def timed(*args, _original=original, _label=label, **kwargs):
                started = time.perf_counter_ns()
                try:
                    return _original(*args, **kwargs)
                finally:
                    elapsed = time.perf_counter_ns() - started
                    with lock:
                        current = totals.setdefault(_label, [0, 0])
                        current[0] += 1
                        current[1] += elapsed

            stack.enter_context(patch.object(module, attribute, timed))
        yield totals


def stage_report(totals: dict[str, list[int]]) -> dict[str, dict[str, int | float]]:
    return {key: {"calls": value[0], "total_ms": round(value[1] / 1_000_000, 1)}
            for key, value in sorted(totals.items())}
