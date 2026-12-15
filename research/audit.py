"""Independent event accounting and full re-execution over published benchmark data.

This module never trusts the strategy's grades, proposed cause or work totals. It
enumerates interventions only here, after all choices have been locked. It does not
run Langfuse or an LLM to audit the observed actions.
"""

from __future__ import annotations

import argparse
import gzip
import itertools
from functools import lru_cache
from pathlib import Path

from repair_loop.application import CHOICES, DEFAULT, execute
from repair_loop.core import canonical, digest, loads, read, require
from research import bench, cases, model, transfer

GROUPS = ("incident", "fresh", "protected", "later")
EDITS = [{k: v} for k, options in CHOICES.items() for v in options if v != DEFAULT[k]]


def rows(path):
    with gzip.open(path, "rb") as stream:
        for line in stream:
            yield loads(line)


def panel():
    return [*cases.cases("later"), *cases.cases("unseen"), *transfer.cases()]


def catalogue():
    all_cases = panel()
    require(len(all_cases) == 156 and len({c["id"] for c in all_cases}) == len(all_cases))
    training = list(cases.cases("development"))
    train_apps = {c["app"] for c in training}
    seen = set()
    for c in training + all_cases:
        if c["split"] in ("unseen", "transfer"):
            require(c["app"] not in train_apps, "overlapping applications")
        for row in [c["visible"], *(r for g in GROUPS for r in c["suite"][g])]:
            key = digest(row["input"])
            require(key not in seen, "request reused across splits")
            seen.add(key)
    return {c["id"]: c for c in all_cases}


def expected_jobs(arm, ids):
    if arm == "model":
        return {(c["id"], "qwen-agent", 6) for c in model.sample()}
    require(arm == "primary")
    methods = (
        "repair",
        "cold",
        "bank-only",
        "direct",
        "nearest",
        "nearest-probe",
        "agent",
        "langfuse",
        "script",
        "gepa",
    )
    return set(itertools.product(ids, methods, (2, 6))) | set(
        itertools.product(ids, ("direct-sweep", "no-cache"), (6,))
    )


@lru_cache(maxsize=48000)
def cold_execution(encoded, edit):
    row = loads(encoded)
    patch = loads(edit)
    result = execute(row["input"], DEFAULT | patch)
    return (result["output"], result["output"] == row["expected"], len(result["trace"]["calls"]))


def outcome(row, patch, rank=1):
    value, ok, calls = cold_execution(canonical(row), canonical(patch))
    return {"out": value, "pass": ok, "calls": calls, "rank": rank}


def add_cost(entries):
    return {
        "requests": len(entries),
        "rankings": sum(x["rank"] for x in entries),
        "lookups": sum(x["calls"] for x in entries),
    }


def verify_bank(development, published, manifest):
    costs = []
    expected = []
    from repair_loop.planner import features, public_case

    for case in development:
        first = case["suite"]["incident"][0]
        result = execute(first["input"], DEFAULT)
        flags = features(public_case(first["input"], result, first["expected"], DEFAULT, DEFAULT))
        costs.append(outcome(first, {}))
        for action in EDITS:
            observations = []
            for r in [first, case["visible"], *(x for g in GROUPS[1:] for x in case["suite"][g])]:
                event = outcome(r, action)
                observations.append(event)
                costs.append(event)
                if not event["pass"]:
                    break
            expected.append(
                {
                    "source": case["id"],
                    "patch": action,
                    "features": flags,
                    "query": first["input"]["query"],
                    "pass": observations[-1]["pass"],
                    "results": observations,
                }
            )
    require(digest(expected) == manifest["bank"] == digest(published), "training data differ")
    require(add_cost(costs) == manifest["training_cost"], "training cost mismatch")


def verify_row(case, row):
    require(digest(case) == row["binding"], "trial input changed")
    method = row["method"]
    if method == "qwen-agent":
        model.checked(case, row.get("model"))
    else:
        require("model" not in row)
    require(type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0 and row["human_edits"] == 0)
    control = outcome(case["suite"]["incident"][0], {})
    require(row["control"] == control and not control["pass"], "invalid control")
    observed = [control]
    require(len(row["attempts"]) <= row["budget"], "overspent budget")
    for event in row["attempts"]:
        patch = event["patch"]
        require(
            patch in EDITS and type(event["item"]) is int and event["item"] in (0, 1),
            "invalid intervention",
        )
        sample = case["visible"] if event["item"] else case["suite"]["incident"][0]
        field = next(iter(patch))
        cached = (
            not event["item"]
            and method != "no-cache"
            and field not in ("prompt", "retrieval.tokens", "retrieval.rank")
        )
        grade = outcome(sample, patch, int(not cached))
        require(
            canonical(event) == canonical({"item": event["item"], "patch": patch, **grade}),
            "incorrect probe",
        )
        observed.append(grade)
    locked = row["patch"]
    require(locked is None or locked in EDITS, "illegal proposal")
    scores = {}
    if locked:
        for g in GROUPS:
            scores[g] = []
            for sample in case["suite"][g]:
                before = outcome(sample, {})
                after = outcome(sample, locked)
                scores[g].append({"before": before, "after": after})
                observed.extend([before, after])
    require(canonical(scores) == canonical(row["checks"]), "verification mismatch")
    require(add_cost(observed) == row["cost"], "charge mismatch")
    require(int(bool(locked)) == row["review_candidates"], "review count mismatch")
    passed = {g: all(r["after"]["pass"] for r in outcomes) for g, outcomes in scores.items()}
    initial = bool(locked) and all(passed[g] for g in GROUPS[:-1])
    require(
        row["pre_followup"] is initial and row["durable"] is (initial and passed["later"]),
        "incorrect durability",
    )
    require(
        row["regressions"]
        == sum(
            1 for p in scores.get("protected", []) if p["before"]["pass"] and not p["after"]["pass"]
        ),
        "incorrect regression count",
    )
    claim = row["claim"]
    require(claim is None or (locked and claim in locked), "invalid claim")
    evidence = [x for x in row["attempts"] if x["item"] == 0]
    positive = any(x["pass"] and x["patch"] == locked for x in evidence)
    rival = any(not x["pass"] and claim not in x["patch"] for x in evidence)
    require(
        row["unsupported"] is bool(claim and not (positive and rival))
        and row["contradicted"] is bool(claim and case["cause"] and claim != case["cause"]),
        "incorrect diagnosis flag",
    )
    if method == "langfuse":
        native = [
            {"patch": a["patch"], "grades": [int(a["pass"]), int(b["pass"])]}
            for a, b in zip(row["attempts"][::2], row["attempts"][1::2])
        ]
        require(native and native == row["native"], "missing SDK score")
    else:
        require(not row["native"], "unexpected SDK score")


def enumerate_edits(case):
    successful = []
    fields = set()
    changed = 0
    for action in EDITS:
        scores = {g: all(outcome(x, action)["pass"] for x in case["suite"][g]) for g in GROUPS}
        if scores["incident"]:
            fields.update(action)
        if scores["fresh"] != scores["later"]:
            changed += 1
        if all(scores.values()):
            successful.append(action)
    return {
        "id": case["id"],
        "rescuing_fields": sorted(fields),
        "durable_edits": successful,
        "changed_horizon": changed,
    }


def verify_set(case_map, records, arm, bank, check_decisions=True):
    remaining = expected_jobs(arm, case_map)
    index = {}
    for row in records:
        key = row["id"], row["method"], row["budget"]
        require(key in remaining, "duplicate or unexpected trial")
        remaining.remove(key)
        case = case_map[key[0]]
        verify_row(case, row)
        if check_decisions:
            # The direct sweep is a matched implementation of the native SDK control flow.
            method = "direct-sweep" if key[1] == "langfuse" else key[1]
            check = bench.evaluate(case, bank, method, key[2], row.get("model"))
            for field in ("patch", "attempts", "claim", "reflections"):
                require(canonical(check[field]) == canonical(row[field]), "decision trace mismatch")
        index[key] = row
    require(not remaining, "incomplete trial set")
    if arm == "primary":
        for cid in case_map:
            for a, b in (("direct-sweep", "langfuse"), ("repair", "no-cache")):
                first, second = index[cid, a, 6], index[cid, b, 6]
                require(
                    first["patch"] == second["patch"] and first["checks"] == second["checks"],
                    "paired control failed",
                )
    return list(index.values())


def audit(directory, check_decisions=True):
    manifest = read(directory / "manifest.json")
    require(manifest["protocol"] == bench.signature(), "stale code")
    arm = manifest["arm"]
    case_map = catalogue()
    published = list(rows(directory / "cases.jsonl.gz"))
    require(
        manifest["panel"] == digest(list(case_map.values())) == digest(published),
        "case digest mismatch",
    )
    bank = list(rows(directory / "bank.jsonl.gz"))
    verify_bank(cases.cases("development"), bank, manifest)
    trials = verify_set(case_map, rows(directory / "trials.jsonl.gz"), arm, bank, check_decisions)
    require(len(trials) == manifest["n"], "manifest size")
    return manifest, case_map, trials


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    args = p.parse_args()
    info, tests, records = audit(args.directory)
    print(f"Verified {len(records)} locked trials in {info['arm']}.")
