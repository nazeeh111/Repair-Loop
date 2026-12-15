"""Rebuild primary and supplementary analyses offline from the release records."""

from __future__ import annotations

import statistics
import tempfile
from collections import defaultdict
from pathlib import Path

from repair_loop import knowledge
from repair_loop.core import canonical, digest, read, require
from research import analysis, audit, cost_limits, model, order_check

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
DATA = EVIDENCE / "analysis"


def replication(primary):
    """Check the timing-free record hashes and the complete timing series."""
    meta, cases, trials = primary
    report = read(DATA / "replication.json")
    second = report["replicate_manifest"]
    for k in ("n", "protocol", "arm", "bank", "panel", "training_cost"):
        require(second[k] == meta[k], "incompatible replication")
    require(meta["protocol"] == report["protocol"])
    repeat = list(audit.rows(DATA / "repeat-times.jsonl.gz"))
    require(digest(repeat) == report["times_digest"], "replication measurements changed")
    original_times = defaultdict(list)
    new_times = defaultdict(list)
    stripped = []
    for trial, obs in zip(trials, repeat, strict=True):
        require(all(trial[k] == obs[k] for k in ("method", "budget", "id")), "unpaired repeat")
        require(type(obs["elapsed_ns"]) is int and obs["elapsed_ns"] > 0)
        key = trial["method"], trial["budget"]
        original_times[key].append(trial["elapsed_ns"])
        new_times[key].append(obs["elapsed_ns"])
        stripped.append({k: v for k, v in trial.items() if k != "elapsed_ns"})
    require(len(report["latencies"]) == len(original_times))
    for (method, cap), r in zip(sorted(original_times), report["latencies"], strict=True):
        require(
            r["method"] == method
            and r["budget"] == cap
            and r["n"] == len(original_times[method, cap])
            and r["original_median_ns"] == statistics.median(original_times[method, cap])
            and r["replicate_median_ns"] == statistics.median(new_times[method, cap]),
            "incorrect replication summary",
        )
    bank = list(audit.rows(EVIDENCE / "primary/bank.jsonl.gz"))
    require(knowledge.pack(bank) == read(EVIDENCE / "development-bank.json"), "wrong prior")
    for name, items in (("bank", bank), ("cases", list(cases.values())), ("trials", stripped)):
        require(
            report["matched"][name] == {"n": len(items), "digest_without_latency": digest(items)},
            "repeated decisions differ",
        )


def check_order():
    source = EVIDENCE / "order/reversed.jsonl.gz"
    provenance = read(EVIDENCE / "model/provenance.json")
    require(
        provenance["weights_sha256"] == model.WEIGHT
        and provenance["worker_source_revision"] == model.WORKER
    )
    for row in audit.rows(source):
        require(row["worker_binary"] == provenance["worker_binary_sha256"], "worker changed")
    results = order_check.summarize(EVIDENCE / "model", source)
    require(results == read(DATA / "order.json"), "reversal analysis changed")


def controller(trials):
    """Check the stable, public projection of the installed worker receipts."""
    expected = {}
    for t in trials:
        if t["method"] != "repair" or t["budget"] != 6:
            continue
        winners = {next(iter(x["patch"])) for x in t["attempts"] if x["pass"]}
        outcome = "ambiguous" if len(winners) > 1 else "insufficient"
        expected[t["id"]] = {
            "case": t["id"],
            "candidate": t["patch"],
            "rolled_back": t["durable"],
            "verdict": "verified" if t["durable"] else "keep",
            "status": "separated" if t["patch"] else outcome,
            "probes": len(t["attempts"]),
            "verified_pairs": sum(map(len, t["checks"].values())),
            "initial_version_active": True,
        }
    require(
        read(EVIDENCE / "controller-all.json") == list(expected.values()),
        "full worker check differs",
    )
    sample = read(EVIDENCE / "controller.json")
    require(len(sample) == len({r["case"] for r in sample}) == 27)
    require(all(row == expected[row["case"]] for row in sample), "sample worker check differs")


def public_reports():
    data = read(EVIDENCE / "public-issues.json")
    require(digest((ROOT / "research/issues.py").read_text()) == data["code"], "issue code changed")
    for key in ("retrieval", "tool"):
        issue = data[key]
        require(issue["restored"] == issue["contrast"][0] and issue["durable"])
        require([x["pass"] for x in issue["contrast"]] == [False, False, True])
        calls = list(issue["contrast"]) + [issue["restored"]]
        for cohort in audit.GROUPS:
            pairs = issue["checks"][cohort]
            require(pairs, "empty group")
            for row in pairs:
                old, new = row["before"], row["after"]
                require(old["input"] == new["input"] and old["expected"] == new["expected"])
                require(new["pass"] and (old["pass"] or cohort != "protected"))
                require(new["action"] == issue["candidate"])
                calls.extend([old, new])
        require(len(calls) == issue["calls"])
        for event in calls:
            require(event["pass"] is (canonical(event["output"]) == canonical(event["expected"])))


def main():
    primary = audit.audit(EVIDENCE / "primary")
    print("Primary trials", len(primary[2]), flush=True)
    supplement = audit.audit(EVIDENCE / "model")
    print("Model trials", len(supplement[2]), flush=True)
    replication(primary)
    check_order()
    controller(primary[2])
    public_reports()
    print(
        "Checked repeat measurements, model order, worker receipts and public issue records",
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="rebuild-") as td:
        out = Path(td)
        analysis.summarize(out, *primary)
        analysis.model_summary(out, primary, supplement)
        analysis.csv_file(out / "work-limits.csv", cost_limits.build(primary[1], primary[2]))
        for file in sorted(out.iterdir()):
            archived = DATA / file.name
            if file.name.endswith(".gz"):
                require(list(audit.rows(file)) == list(audit.rows(archived)), "enumeration changed")
            else:
                require(file.read_bytes() == archived.read_bytes(), file.name + " differs")
            print("Matched", file.name, flush=True)


if __name__ == "__main__":
    main()
