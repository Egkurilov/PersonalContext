"""Run a bounded synthetic loopback ingest benchmark on Windows."""

import argparse
import json
import sys

from http_benchmark_run import run_http
from http_benchmark_setup import synthetic_profile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", type=int, default=10000)
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    if sys.platform != "win32" or not 1 <= args.live <= 900000 or not 1 <= args.rounds <= 20:
        parser.error("Windows and bounded synthetic arguments required")
    with synthetic_profile(args.live) as (path, root, devices, sources):
        report = run_http(path, root, devices, sources, args.live, args.rounds)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
