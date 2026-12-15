"""Check a separately executed primary run against the published, timing-free decisions."""

from __future__ import annotations

import argparse
import statistics
from collections import defaultdict
from pathlib import Path

from repair_loop.core import canonical, digest, read, require
from research import audit, bench


def compare(source, published):
    """The second run's measurements may vary. No decision or charge may vary."""
    files = {}
    rates = []
    measured = defaultdict(list)
    reference = defaultdict(list)
    original = read(published / "manifest.json")
    current = read(source / "manifest.json")
    require(original["arm"] == current["arm"] == "primary", "a primary run is required")
    require(original["protocol"] == current["protocol"] == bench.signature(), "source divergence")
    for name in ("cases", "bank", "trials"):
        a, b = [list(audit.rows(root / (name + ".jsonl.gz"))) for root in (published, source)]
        if name == "trials":
            for entries, accumulator in ((a, reference), (b, measured)):
                for r in entries:
                    ns = r.pop("elapsed_ns")
                    require(type(ns) is int and ns > 0)
                    accumulator[(r["method"], r["budget"])].append(ns)
        require(digest(a) == digest(b), "non-timing field differs")
        files[name] = {"n": len(a), "digest_without_latency": digest(b)}
    for (method, cap), values in sorted(measured.items()):
        rates.append(
            {
                "method": method,
                "budget": cap,
                "n": len(values),
                "original_median_ns": statistics.median(reference[(method, cap)]),
                "replicate_median_ns": statistics.median(values),
            }
        )
    return {
        "matched": files,
        "protocol": original["protocol"],
        "latencies": rates,
        "replicate_manifest": current,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replicate", type=Path)
    parser.add_argument("--original", type=Path, default=Path("evidence/primary"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--times", type=Path, help="retain second-run latency per trial")
    args = parser.parse_args()
    results = compare(args.replicate, args.original)
    if args.times:
        raw = [
            {k: r[k] for k in ("id", "method", "budget", "elapsed_ns")}
            for r in audit.rows(args.replicate / "trials.jsonl.gz")
        ]
        bench.write_rows(args.times, raw)
        results["times_digest"] = digest(raw)
    if args.out:
        bench.atomic(args.out, (canonical(results) + "\n").encode())
    print(canonical(results["matched"]))
