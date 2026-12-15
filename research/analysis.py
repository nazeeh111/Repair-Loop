"""Rebuild tables from audited events; do not silently drop failures or missing pairs."""

from __future__ import annotations

import argparse
import csv
import io
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from repair_loop.core import canonical, digest, require
from research import audit, bench

FIELDS = ("requests", "rankings", "lookups")


def ratio(x, y):
    return round(x / y, 6) if y else None


def quantile(xs, p):
    return sorted(xs)[max(0, math.ceil(p * len(xs)) - 1)]


def cost(row):
    return sum(row["cost"].values())


def totals(observations, oracle):
    rows = list(observations)
    times = [r["elapsed_ns"] / 1e6 for r in rows]
    counts = {k: sum(r["cost"][k] for r in rows) for k in FIELDS}
    durable = sum(r["durable"] for r in rows)
    successes = sum(r["pre_followup"] for r in rows)
    work = sum(counts.values())
    claims = [r for r in rows if r["claim"] is not None]
    result = {
        "n": len(rows),
        "durable": durable,
        "rate": ratio(durable, len(rows)),
        "verified": successes,
        "late_failures": successes - durable,
        "abstained": sum(r["patch"] is None for r in rows),
        "claims": len(claims),
        "unsupported": sum(r["unsupported"] for r in claims),
        "contradicted": sum(r["contradicted"] for r in claims),
        "unsupported_or_contradicted": sum(r["unsupported"] or r["contradicted"] for r in claims),
        "ambiguous_claims": sum(len(oracle[r["id"]]["rescuing_fields"]) > 1 for r in claims),
        "unknown_mechanism_claims": sum(oracle[r["id"]]["unknown"] for r in claims),
        "regressed_incidents": sum(bool(r["regressions"]) for r in rows),
        "regressed_requests": sum(r["regressions"] for r in rows),
        "protected_tested": sum(len(r["checks"].get("protected", [])) for r in rows),
        "human_edits": sum(r["human_edits"] for r in rows),
        "review_candidates": sum(r["review_candidates"] for r in rows),
        "probed_candidates": sum(len({canonical(a["patch"]) for a in r["attempts"]}) for r in rows),
        "trials": sum(len(r["attempts"]) for r in rows),
        "median_ms": round(statistics.median(times), 6),
        "p95_ms": round(quantile(times, 0.95), 6),
        "seconds": round(sum(times) / 1e3, 6),
        **counts,
        "work": work,
        "failed_work": sum(cost(r) for r in rows if not r["durable"]),
        "work_per_verified": ratio(work, successes),
        "work_per_durable": ratio(work, durable),
        "requests_per_durable": ratio(counts["requests"], durable),
        "rank_heavy": ratio(work + 4 * counts["rankings"], durable),
        "tool_heavy": ratio(work + 4 * counts["lookups"], durable),
        "elapsed_ms_per_durable": ratio(sum(times), durable),
    }
    return result


def paired(a, b, cases, *, reps=10000):
    """Pair within case and sample whole applications, retaining the ratio denominator."""
    A, B = ({x["id"]: x for x in arm} for arm in (a, b))
    require(A.keys() == B.keys() and len(A) == len(a) == len(b), "not paired")
    groups = defaultdict(list)
    for key in sorted(A):
        groups[cases[key]["app"]].append(int(A[key]["durable"]) - int(B[key]["durable"]))
    diff = [(sum(d), len(d)) for d in groups.values()]
    n = len(A)
    average = ratio(sum(x for x, _ in diff), n)
    ci = [None, None]
    if len(groups) >= 4:
        rng = random.Random(1776)
        draws = []
        for _ in range(reps):
            sampled = rng.choices(diff, k=len(diff))
            draws.append(sum(x for x, _ in sampled) / sum(m for _, m in sampled))
        ci = [round(quantile(draws, p), 6) for p in (0.025, 0.975)]
    return {
        "n": n,
        "clusters": len(groups),
        "wins": sum(A[k]["durable"] > B[k]["durable"] for k in A),
        "losses": sum(A[k]["durable"] < B[k]["durable"] for k in A),
        "difference": average,
        "lo": ci[0],
        "hi": ci[1],
        "work_difference": sum(cost(A[k]) - cost(B[k]) for k in A),
    }


def csv_file(path, rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    bench.atomic(path, stream.getvalue().encode())


def summarize(out, manifest, cases, trials):
    oracle = {
        c["id"]: audit.enumerate_edits(c) | {"unknown": c["cause"] is None} for c in cases.values()
    }
    rows = []
    comparisons = []
    for budget in (2, 6):
        for dimension, levels in (
            ("all", ["all"]),
            ("split", ["later", "unseen", "transfer"]),
            ("family", ["retrieval", "tool", "mixed"]),
            ("app", sorted({c["app"] for c in cases.values()})),
        ):
            for level in levels:
                arms = defaultdict(list)
                for row in trials:
                    if row["budget"] == budget and (
                        dimension == "all" or cases[row["id"]][dimension] == level
                    ):
                        arms[row["method"]].append(row)
                for method, traces in sorted(arms.items()):
                    header = {
                        "dimension": dimension,
                        "group": level,
                        "budget": budget,
                        "method": method,
                    }
                    rows.append(header | totals(traces, oracle))
                    if dimension != "app" and method != "repair":
                        comparisons.append(header | paired(arms["repair"], traces, cases))
    count = Counter()
    for c in cases.values():
        row = oracle[c["id"]]
        count["repairable"] += int(bool(row["durable_edits"]))
        count["ambiguous"] += int(len(row["rescuing_fields"]) > 1)
        count["changed_followup"] += int(row["changed_horizon"] > 0)
        count["unknown"] += int(row["unknown"])
    report = {
        "trial_hash": digest(trials),
        "protocol": manifest["protocol"],
        "scope": dict(count),
        "bank_work": sum(manifest["training_cost"].values()),
        "n": len(trials),
        "cases": len(cases),
        "outcomes": [r for r in rows if r["group"] == "all"],
        "paired": [c for c in comparisons if c["group"] == "all"],
    }
    out.mkdir(parents=True, exist_ok=True)
    bench.write_rows(out / "enumeration.jsonl.gz", oracle.values())
    csv_file(out / "groups.csv", rows)
    csv_file(out / "paired.csv", comparisons)
    bench.atomic(out / "summary.json", (canonical(report) + "\n").encode())
    return report


def model_summary(out, primary, supplement):
    _, cases, all_trials = primary
    _, same, model_trials = supplement
    require(len(model_trials) == 20 and cases == same, "mismatched model sample")
    ids = {r["id"] for r in model_trials}
    oracle = {k: audit.enumerate_edits(cases[k]) | {"unknown": False} for k in ids}
    subset = {"qwen-agent": model_trials}
    for m in ("agent", "repair", "langfuse", "script", "gepa", "cold", "direct"):
        subset[m] = [
            r for r in all_trials if r["method"] == m and r["id"] in ids and r["budget"] == 6
        ]
    data = {
        "n": len(model_trials),
        "totals": {k: totals(v, oracle) for k, v in subset.items()},
        "differences": {
            k: paired(v, model_trials, cases) for k, v in subset.items() if k != "qwen-agent"
        },
        "valid_choices": sum(r["model"]["choice"] is not None for r in model_trials),
        "first_hit": sum(r["attempts"][0]["pass"] for r in model_trials),
        "prefill_tokens": sum(r["model"]["prompt_tokens"] for r in model_trials),
        "decode_tokens": sum(r["model"]["sampled_tokens"] for r in model_trials),
        "setup_seconds": model_trials[0]["model"]["setup_s"],
        "inference_seconds": round(sum(r["model"]["elapsed_s"] for r in model_trials), 6),
    }
    bench.atomic(out / "model-summary.json", (canonical(data) + "\n").encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    primary = audit.audit(args.directory)
    result = summarize(args.out, *primary)
    if args.model:
        model_summary(args.out, primary, audit.audit(args.model))
    print(result["scope"])
    for r in result["outcomes"]:
        print(r["budget"], r["method"], r["durable"], r["late_failures"], r["work_per_durable"])
