"""Bounded synthetic provenance-slice benchmark without personal data."""

import argparse
import json
import time
import tracemalloc
from fractions import Fraction

from personalcontext.timeline.segments.build import build_slices
from personalcontext.timeline.segments.model import EvidenceInterval


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=30_000)
    parser.add_argument("--fraction-digits", type=int, default=0)
    args = parser.parse_args()
    if not 1 <= args.events <= 100_000 or not 0 <= args.fraction_digits <= 104:
        parser.error("events or fraction precision out of bounds")
    offset = Fraction(1, 10**args.fraction_digits) if args.fraction_digits else 0
    tracemalloc.start()
    try:
        started = time.perf_counter()
        events = (EvidenceInterval(f"{index:08x}-0000-4000-8000-000000000001", f"synthetic-{index % 3}",
                  "app_active", (index // 3) * 60_000 + offset, (index // 3) * 60_000 + 300_000 + offset,
                  300_000, "measured", 1)
                  for index in range(args.events))
        slices = build_slices(events)
        elapsed = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    counts = [len(range(device, args.events, 3)) for device in range(3)]
    expected_slices = sum(min(2 * count - 1, count + 4) for count in counts if count)
    expected_duration = sum((count - 1) * 60_000 + 300_000 for count in counts if count)
    expected_references = sum(count * min(count, 5) for count in counts)
    duration = sum(value.end_ms - value.start_ms for value in slices)
    references = sum(len(value.activity_evidence) for value in slices)
    if len(slices) != expected_slices or duration != expected_duration or references != expected_references:
        raise RuntimeError("Synthetic aggregate mismatch")
    print(json.dumps({"scope": "synthetic overlapping per-device spans; not timeline API or release acceptance",
                      "events": args.events, "fraction_digits": args.fraction_digits,
                      "devices": sum(count > 0 for count in counts), "slices": len(slices),
                      "references": references,
                      "device_duration_ms": expected_duration, "elapsed_seconds": round(elapsed, 2),
                      "python_peak_mib": round(peak / 1024 / 1024, 3)}))


if __name__ == "__main__":
    main()
