"""Compare the study with the installed controller on real, isolated worker runs.

Run with the Python interpreter of an environment containing the wheel. Use
absolute script paths if launching the script from outside the checkout.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if "--checkout" in sys.argv:
    sys.path.insert(0, str(ROOT))

from repair_loop.application import CHOICES, DEFAULT, execute, observe
from repair_loop.core import Refusal, canonical, digest, read, require
from repair_loop.ledger import Ledger
from repair_loop.loop import binding, investigate, promote


def read_stream(name):
    path = ROOT / "evidence" / "primary" / (name + ".jsonl.gz")
    with gzip.open(path) as stream:
        return [json.loads(line) for line in stream]


def panel(cases, rows):
    """Cover a pass in each application and family, plus all three refusal paths."""
    selected = []
    for app in sorted({c["app"] for c in cases.values()}):
        for family in ("retrieval", "tool"):
            matches = [
                row
                for row in rows
                if cases[row["id"]]["app"] == app
                and cases[row["id"]]["family"] == family
                and row["durable"]
            ]
            selected.append(min(matches, key=lambda r: digest(["controller-27", r["id"]])))
    for reason in ("regression", "ambiguous", "compound"):
        matches = [
            r
            for r in rows
            if not r["durable"]
            and (
                r["regressions"]
                if reason == "regression"
                else cases[r["id"]]["fault"]
                == ("two-routes" if reason == "ambiguous" else "two-stage")
            )
        ]
        selected.append(min(matches, key=lambda r: digest(["controller-27", r["id"]])))
    return selected


def run(case, target, root, bank):
    suite = case["suite"]
    grant = {
        "app": suite["app"],
        "environment": "replay",
        "edit": list(CHOICES),
        "budget": 6,
        "promote": True,
        "rollback": True,
    }
    directory = root / case["id"]
    store = (
        Ledger(directory)
        if (directory / "history.sqlite3").exists()
        else Ledger.create(directory, DEFAULT, grant, bank)
    )
    require(
        store.grant() == grant and read(directory / "knowledge.json") == bank, "workspace changed"
    )
    history = store.history()
    head = history[-1]
    trace = observe(suite["incident"][0]["input"], DEFAULT)
    active = None
    require(history[0]["config"] == DEFAULT and history[0]["grant"] == digest(grant))
    if len(history) == 1:
        report = investigate(store, suite, trace)
    else:
        # Resume only this case's original run. An already restored pointer stays restored.
        require(
            [h["kind"] for h in history]
            in (
                ["initialize", "promote"],
                ["initialize", "promote", "rollback"],
            )
            and target["durable"],
            "unexpected controller history",
        )
        active = history[1]
        require(active["release"] == digest(DEFAULT | target["patch"]))
        report = store.report(active["ref"])
        require(
            report["context"] == binding(suite, trace, history[0], grant, bank["digest"]),
            "controller evidence changed",
        )
        if len(history) == 3:
            require(head["ref"] == active["hash"] and head["config"] == DEFAULT)
    require(report["provider"] == "weighted" and report["diagnosis"]["patch"] == target["patch"])
    changes = report["diagnosis"]["tests"]
    require(len(changes) == len(target["attempts"]), "different number of probes")
    for change, attempt in zip(changes, target["attempts"], strict=True):
        require(
            (change["patch"], change["pass"], change["calls"], change["response"])
            == (attempt["patch"], attempt["pass"], attempt["calls"], digest(attempt["out"])),
            "probe mismatch",
        )
    require(set(target["checks"]) == set(report["checks"]))
    for group, checks in target["checks"].items():
        for actual, wanted in zip(report["checks"][group]["rows"], checks, strict=True):
            for v in ("before", "after"):
                require(
                    actual[v]["response"] == digest(wanted[v]["out"])
                    and actual[v]["pass"] == wanted[v]["pass"]
                    and actual[v]["calls"] == wanted[v]["calls"],
                    "worker response mismatch",
                )
    require((report["verdict"] == "verified") == target["durable"], "verdict mismatch")
    if target["durable"]:
        if active is None:
            active = promote(store, suite, trace, report["id"])
        if head["kind"] != "rollback":
            use = suite["later"][-1]
            require(store.snapshot()[0] == active)
            require(execute(use["input"], active["config"])["output"] == use["expected"])
            restored = store.rollback(active["hash"])
            require(restored["config"] == DEFAULT)
    else:
        try:
            promote(store, suite, trace, report["id"])
        except Refusal:
            pass
        else:
            raise AssertionError("failed result was promoted")
        require(store.history()[-1] == head)
    return {
        "case": case["id"],
        "candidate": target["patch"],
        "verdict": report["verdict"],
        "status": report["diagnosis"]["status"],
        "probes": len(changes),
        "verified_pairs": sum(map(len, target["checks"].values())),
        "rolled_back": target["durable"],
        "initial_version_active": store.history()[-1]["config"] == DEFAULT,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkout", action="store_true", help="use the checkout instead of a wheel"
    )
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--all", action="store_true", help="exercise all 156 incidents")
    args = parser.parse_args()
    data = {c["id"]: c for c in read_stream("cases")}
    records = [r for r in read_stream("trials") if r["method"] == "repair" and r["budget"] == 6]
    prior = read(ROOT / "evidence/development-bank.json")
    require(len(records) == len(data) == 156 and {r["id"] for r in records} == set(data))
    results = []
    args.work.mkdir(parents=True, exist_ok=True)
    for row in records if args.all else panel(data, records):
        result = run(data[row["id"]], row, args.work, prior)
        print(canonical(result), flush=True)
        results.append(result)
    (args.work / "controller.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
