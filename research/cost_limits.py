"""Post hoc cost limits on frozen trajectories. No proposals or grades are changed."""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from repair_loop.core import require
from research import analysis, audit


def limit(trials, ceiling):
    """Stop at the last affordable unit. A partial trajectory earns no credit."""
    require(type(ceiling) is int and ceiling >= 0, "invalid ceiling")
    completed = durable = spent = failed = 0
    for cost, passed in trials:
        completed += int(cost <= ceiling)
        spent += min(cost, ceiling)
        if passed and cost <= ceiling:
            durable += 1
        else:
            failed += min(cost, ceiling)
    return {
        "limit": ceiling,
        "n": len(trials),
        "durable": durable,
        "completed_without_repair": completed - durable,
        "exhausted": len(trials) - completed,
        "work": spent,
        "failed_work": failed,
        "work_per_durable": analysis.ratio(spent, durable),
    }


def build(cases, rows):
    """For both trial caps publish every integer limit up through the largest charge."""
    groups = defaultdict(list)
    largest = 0
    for r in rows:
        cost = analysis.cost(r)
        largest = max(cost, largest)
        for group in ("all", cases[r["id"]]["family"]):
            groups[r["budget"], group, r["method"]].append((cost, r["durable"]))
    result = []
    for (budget, group, method), trials in sorted(groups.items()):
        prefix = {"budget": budget, "group": group, "method": method}
        for ceiling in range(largest + 1):
            result.append(prefix | limit(trials, ceiling))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    manifest, cases, trials = audit.audit(args.directory)
    require(manifest["arm"] == "primary", "use the primary study")
    results = build(cases, trials)
    analysis.csv_file(args.out, results)
    print("Rebuilt", len(results), "work-limit records through", results[-1]["limit"], "units")
