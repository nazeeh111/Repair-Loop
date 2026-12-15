"""Matched evaluation driver. No policy gets a handle on a hidden case or grader."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import platform
import random
import time
from pathlib import Path

from repair_loop import planner
from repair_loop.application import DEFAULT, apply, execute, prefix, reusable
from repair_loop.checks import COHORTS, grade
from repair_loop.core import canonical, digest, read, require
from research import cases, model, strategies, transfer

BUDGETS = (2, 6)
ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "repair_loop/application.py",
    "repair_loop/backends.py",
    "research/transfer.py",
    "repair_loop/core.py",
    "repair_loop/planner.py",
    "repair_loop/checks.py",
    "research/bench.py",
    "research/cases.py",
    "research/strategies.py",
    "research/model.py",
)
SDK = "5.3.0"
SOURCE = "45e9ccecddb923287b04b00232552bbfbe4d02bd"


def sdk_version():
    from importlib.metadata import PackageNotFoundError, version

    import langfuse

    try:
        actual = version("langfuse")
    except PackageNotFoundError:
        actual = "source"
    root = Path(langfuse.__file__).resolve().parent
    code = digest(
        {
            x.relative_to(root).as_posix(): hashlib.sha256(x.read_bytes()).hexdigest()
            for x in sorted(root.rglob("*.py"))
        }
    )
    if actual == "source":
        require(
            code == "a5004442529e4aea7e04970f3bab8ba2297bad1eacea12abe1ed28c05adf6d92",
            "unrecognized SDK source",
        )
        import tomllib

        actual = tomllib.loads((root.parent / "pyproject.toml").read_text())["project"]["version"]
    require(actual == SDK, "SDK version mismatch")
    return {"version": actual, "python_sources": code}


def signature():
    return digest({s: hashlib.sha256((ROOT / s).read_bytes()).hexdigest() for s in SOURCES})


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".partial")
    with tmp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def write_rows(path, rows):
    data = b"".join((canonical(row) + "\n").encode() for row in rows)
    atomic(path, gzip.compress(data, compresslevel=9, mtime=0))


def record(result, row, cached=False):
    return {
        "out": result["output"],
        "pass": grade(row["expected"], result["output"]),
        "calls": len(result["trace"]["calls"]),
        "rank": int(not cached),
    }


def bank_data():
    """Log positive and negative transfer using only day-one incidents."""
    bank, work = [], []
    for case in cases.cases("development"):
        row = case["suite"]["incident"][0]
        control = execute(row["input"], DEFAULT)
        view = planner.public_case(row["input"], control, row["expected"], DEFAULT, DEFAULT)
        work.append(record(control, row))
        features = planner.features(view)
        for patch in view["actions"]:
            cfg = apply(DEFAULT, patch, DEFAULT)
            tests = (
                row,
                case["visible"],
                *case["suite"]["fresh"],
                *case["suite"]["protected"],
                *case["suite"]["later"],
            )
            scores = []
            for sample in tests:
                r = record(execute(sample["input"], cfg), sample)
                scores.append(r)
                work.append(r)
                if not r["pass"]:
                    break
            bank.append(
                {
                    "source": case["id"],
                    "patch": patch,
                    "features": features,
                    "query": row["input"]["query"],
                    "pass": all(r["pass"] for r in scores),
                    "results": scores,
                }
            )
    return bank, costs(work)


def costs(events):
    return {
        "requests": len(events),
        "rankings": sum(x["rank"] for x in events),
        "lookups": sum(x["calls"] for x in events),
    }


class Bench:
    """Only two public examples are addressable from a policy."""

    def __init__(self, visible, control, budget):
        self.visible = visible
        self.cache = prefix(visible[0]["input"], DEFAULT, control["trace"])
        self.log = []
        self.native = []
        self.notes = []
        self.remaining = budget

    def test(self, patch, idx, reuse):
        require(
            self.remaining > 0 and type(idx) is int and idx in (0, 1),
            "probe budget or split violation",
        )
        self.remaining -= 1
        row = self.visible[idx]
        cfg = apply(DEFAULT, patch, DEFAULT)
        cache = self.cache if reuse and idx == 0 else None
        result = execute(row["input"], cfg, cache=cache)
        score = record(result, row, reusable(cache, row["input"], cfg))
        self.log.append({"patch": patch, "item": idx, **score})
        return {**result, "pass": score["pass"]}


def evaluate(case, bank, policy, budget, preference=None):
    t0 = time.perf_counter_ns()
    row = case["suite"]["incident"][0]
    ctrl = execute(row["input"], DEFAULT)
    control = record(ctrl, row)
    require(not control["pass"], "no failure")
    public = planner.public_case(row["input"], ctrl, row["expected"], DEFAULT, DEFAULT)
    bench = Bench([row, case["visible"]], ctrl, budget)
    require(
        (policy == "qwen-agent") == (preference is not None),
        "model preference missing or unexpected",
    )
    pref = model.checked(case, preference) if policy == "qwen-agent" else None
    patch, claim = strategies.decide(policy, public, bank, bench, pref)
    frozen = canonical(patch)
    checks = {}
    events = [control, *bench.log]
    if patch is not None:
        cfg = apply(DEFAULT, patch, DEFAULT)
        for group in COHORTS:
            results = []
            for sample in case["suite"][group]:
                before = record(execute(sample["input"], DEFAULT), sample)
                after = record(execute(sample["input"], cfg), sample)
                results.append({"before": before, "after": after})
                events.extend([before, after])
            checks[group] = results
    elapsed = time.perf_counter_ns() - t0
    require(canonical(patch) == frozen, "changed during verification")
    verified = bool(checks) and all(
        x["after"]["pass"] for g in ("incident", "fresh", "protected") for x in checks[g]
    )
    durable = verified and all(x["after"]["pass"] for x in checks["later"])
    regressed = sum(
        r["before"]["pass"] and not r["after"]["pass"] for r in checks.get("protected", [])
    )
    supporting = any(x["item"] == 0 and x["pass"] and x["patch"] == patch for x in bench.log)
    contrasting = any(
        x["item"] == 0 and not x["pass"] and claim not in x["patch"] for x in bench.log if claim
    )
    result = {
        "id": case["id"],
        "binding": digest(case),
        "method": policy,
        "budget": budget,
        "control": control,
        "attempts": bench.log,
        "native": bench.native,
        "reflections": bench.notes,
        "patch": patch,
        "claim": claim,
        "unsupported": bool(claim and not (supporting and contrasting)),
        "contradicted": bool(claim and case["cause"] and claim != case["cause"]),
        "checks": checks,
        "pre_followup": verified,
        "durable": durable,
        "regressions": regressed,
        "cost": costs(events),
        "elapsed_ns": elapsed,
        "human_edits": 0,
        "review_candidates": int(patch is not None),
    }
    if policy == "qwen-agent":
        result["model"] = preference
        result["elapsed_ns"] += round(preference["elapsed_s"] * 1e9)
    return result


def plan(panel, arm):
    if arm == "primary":
        jobs = [(c, m, b) for c in panel for b in BUDGETS for m in strategies.POLICIES]
        jobs += [(c, m, max(BUDGETS)) for c in panel for m in ("no-cache", "direct-sweep")]
    elif arm == "model":
        jobs = [(c, "qwen-agent", max(BUDGETS)) for c in model.sample()]
    else:
        jobs = [(c, m, 6) for c in panel[:3] for m in strategies.POLICIES if m != "langfuse"]
    random.Random(2314).shuffle(jobs)
    return jobs


def run(out, arm, limit, preferences):
    code = signature()
    start = time.perf_counter()
    bank, training_cost = bank_data()
    training_s = time.perf_counter() - start
    panel = [c for split in ("later", "unseen") for c in cases.cases(split)]
    panel.extend(transfer.cases())
    jobs = plan(panel, arm)
    info = {
        "protocol": code,
        "arm": arm,
        "bank": digest(bank),
        "panel": digest(panel),
        "training_cost": training_cost,
        "n": len(jobs),
        "python": platform.python_version(),
        "system": platform.system(),
        "arch": platform.machine(),
        "sdk": sdk_version() if arm == "primary" else None,
    }
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.json"
    if manifest.exists():
        existing = read(manifest)
        require(
            {k: v for k, v in existing.items() if k != "training_s"} == info, "checkpoint is stale"
        )
    else:
        atomic(manifest, (canonical({**info, "training_s": round(training_s, 6)}) + "\n").encode())
    if arm == "primary":
        # Offline local dataset experiments only. Do not inherit a live project.
        import socket

        socket.socket.connect = strategies.deny
        strategies.native()
    print("Ready", arm, code, len(jobs), flush=True)
    finished = []
    new = 0
    for case, policy, budget in jobs:
        path = out / "checkpoints" / f"{case['id']}-{policy}-{budget}.json"
        pref = read(preferences / (case["id"] + ".json")) if arm == "model" else None
        if arm == "model":
            model.checked(case, pref)
        key = digest([info, case["id"], policy, budget, pref])
        if path.exists():
            snap = read(path)
            require(
                snap["key"] == key and snap["hash"] == digest([key, snap["row"]]),
                "checkpoint diverged",
            )
            result = snap["row"]
        else:
            if limit and new >= limit:
                print("Checkpointed", len(finished), flush=True)
                return
            result = evaluate(case, bank, policy, budget, pref)
            atomic(
                path,
                (
                    canonical({"key": key, "row": result, "hash": digest([key, result])}) + "\n"
                ).encode(),
            )
            new += 1
        finished.append(result)
        if len(finished) % 100 == 0:
            print("Complete", len(finished), "/", len(jobs), flush=True)
    require(code == signature(), "source changed during run")
    write_rows(out / "trials.jsonl.gz", finished)
    write_rows(out / "bank.jsonl.gz", bank)
    write_rows(out / "cases.jsonl.gz", panel)
    print("Complete", len(finished), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--arm", choices=("primary", "smoke", "model"), default="primary")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--preferences", type=Path, default=Path("work/preferences"))
    a = parser.parse_args()
    run(a.out, a.arm, a.limit, a.preferences)
