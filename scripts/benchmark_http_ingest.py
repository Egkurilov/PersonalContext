"""Run a bounded synthetic loopback ingest benchmark on Windows."""

import argparse
import json
import sys
from contextlib import nullcontext

from http_benchmark_profile import profile_stages, stage_report
from http_benchmark_run import run_http
from http_benchmark_setup import synthetic_profile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", type=int, default=10000)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--profile-stages", action="store_true", help="measure nested synthetic stage totals")
    args = parser.parse_args()
    if sys.platform != "win32" or not 1 <= args.live <= 900000 or not 1 <= args.rounds <= 20:
        parser.error("Windows and bounded synthetic arguments required")
    with synthetic_profile(args.live) as (path, root, devices, sources):
        with profile_stages() if args.profile_stages else nullcontext(None) as stages:
            report = run_http(path, root, devices, sources, args.live, args.rounds)
        if stages is not None:
            report["stage_profile"] = stage_report(stages)
            report["stage_profile_scope"] = "nested totals overlap; instrumentation adds overhead"
    print(json.dumps(report))


if __name__ == "__main__":
    main()
