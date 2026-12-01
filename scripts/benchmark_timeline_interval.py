"""Bounded synthetic interval-union benchmark; no application or user data."""

import argparse
import json
import time
import tracemalloc
from fractions import Fraction

from personalcontext.timeline.intervals.model import Interval
from personalcontext.timeline.intervals.summary import summarize


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=900_000)
    parser.add_argument("--fraction-digits", type=int, default=0)
    args = parser.parse_args()
    if not 1 <= args.events <= 900_000 or not 0 <= args.fraction_digits <= 104:
        parser.error("events or fraction precision out of bounds")
    offset = Fraction(1, 10**args.fraction_digits) if args.fraction_digits else 0
    tracemalloc.start()
    try:
        started = time.perf_counter()
        events = (Interval(f"synthetic-{index % 3}", "web_active" if (index // 3) % 2 else "app_active",
                           (index // 3) * 1000 + offset, (index // 3) * 1000 + 1000 + offset, "measured")
                  for index in range(args.events))
        result = summarize(events)
        elapsed = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    device_active = sum(device.active_ms for device in result.devices)
    if (len(result.devices) != min(args.events, 3) or device_active != args.events * 1000
            or result.wall_ms != ((args.events + 2) // 3) * 1000 or result.concurrent != (args.events > 1)):
        raise RuntimeError("Synthetic aggregate mismatch")
    print(json.dumps({"scope": "synthetic alternating per-device spans; not timeline API or release acceptance",
                      "events": args.events, "fraction_digits": args.fraction_digits, "devices": len(result.devices),
                      "device_active_ms": args.events * 1000, "wall_ms": ((args.events + 2) // 3) * 1000,
                      "concurrent": result.concurrent,
                      "elapsed_seconds": round(elapsed, 2), "python_peak_mib": round(peak / 1024 / 1024, 3)}))


if __name__ == "__main__":
    main()
