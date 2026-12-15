"""Write a self-contained, read-only comparison from the public primary study."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from repair_loop.api import STATIC, styles
from repair_loop.core import canonical, digest, read, require
from research import audit, bench

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / "evidence"


def extract():
    manifest = read(EVIDENCE / "primary/manifest.json")
    summary = read(EVIDENCE / "analysis/summary.json")
    cases = list(audit.rows(EVIDENCE / "primary/cases.jsonl.gz"))
    trials = list(audit.rows(EVIDENCE / "primary/trials.jsonl.gz"))
    require(bench.signature() == manifest["protocol"] == summary["protocol"], "stale sources")
    require(digest(cases) == manifest["panel"] and digest(trials) == summary["trial_hash"])
    require(len(cases) == summary["cases"] and len(trials) == summary["n"] == manifest["n"])
    panel = {}
    for c in cases:
        panel[c["id"]] = {
            "family": c["family"],
            "split": c["split"],
            "app": c["app"],
            "fault": c["fault"],
            "query": c["suite"]["incident"][0]["input"]["query"],
            "runs": {"2": {}, "6": {}},
        }
    remaining = audit.expected_jobs("primary", panel)
    binding = {c["id"]: digest(c) for c in cases}
    for t in trials:
        key = t["id"], t["method"], t["budget"]
        require(key in remaining and binding[t["id"]] == t["binding"])
        remaining.remove(key)
        charge = t["cost"]
        panel[t["id"]]["runs"][str(t["budget"])][t["method"]] = {
            "q": charge["requests"],
            "r": charge["rankings"],
            "t": charge["lookups"],
            "ok": t["durable"],
            "verified": t["pre_followup"],
            "regressed": t["regressions"],
            "patch": t["patch"],
            "claim": t["claim"],
            "unsupported": t["unsupported"],
            "contradicted": t["contradicted"],
            "ns": t["elapsed_ns"],
            "probes": len(t["attempts"]),
        }
    require(not remaining)
    return {"panel": panel, "hash": summary["trial_hash"], "bank": summary["bank_work"]}


def render():
    body = (HERE / "explorer.html").read_text()
    code = (HERE / "explorer.js").read_text()
    payload = (
        canonical(extract()).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    )
    fonts = "\n".join(re.findall(r"@font-face\{[^}]+\}", styles()))
    require(fonts.count("data:font/woff2;base64") == 4)
    license_note = (STATIC / "PLEX-LICENSE.txt").read_text().replace("--", "- -")
    body = body.replace("/* PLEX */", fonts).replace(
        "<!-- FONT LICENSE -->", f"<!--{license_note}-->"
    )
    return body.replace("/* INTERACTION */", code).replace("/* DATA */", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    document = render()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as stream:
        stream.write(document)
    print("Wrote offline primary comparison to", args.out)
