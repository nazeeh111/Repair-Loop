"""Consumer acceptance. Run from a clean source checkout, with no network or credentials."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(value, reason):
    if not value:
        raise RuntimeError(reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument(
        "--cli",
        type=Path,
        help="check a wheel-installed executable instead of installing a checkout",
    )
    args = parser.parse_args()
    check(1 <= args.repeat <= 100, "repeat must be 1..100")
    env = {"PATH": os.defpath, "PYTHON": sys.executable}
    receipts = []
    with tempfile.TemporaryDirectory(prefix="repair-acceptance-") as folder:
        test = Path(folder)
        if args.cli:
            cli = args.cli.resolve()
        else:
            result = subprocess.run(
                [str(ROOT / "install.sh"), "--prefix", str(test / "installed")],
                cwd=test,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            cli = Path(result.stdout.strip())
            check(cli.is_file(), "installer did not return the executable")

        def invoke(*argv):
            return json.loads(
                subprocess.run(
                    [str(cli), *map(str, argv)],
                    cwd=test,
                    env=env,
                    timeout=300,
                    capture_output=True,
                    check=True,
                    text=True,
                ).stdout
            )

        for attempt in range(args.repeat):
            location = test / f"journal-{attempt}"
            scenarios = invoke("demo", "--out", location)
            check([s["scenario"] for s in scenarios] == ["retrieval", "tool"], "missing incident")
            for row in scenarios:
                kind = row["scenario"]
                expected = "candidate truncation" if kind == "retrieval" else "argument encoding"
                check(row["diagnosis"] == expected, "unexpected diagnosis")
                probe = {next(iter(t["patch"])): t["pass"] for t in row["probes"]}
                check(
                    probe
                    == {"retrieval.depth": kind == "retrieval", "code.argument": kind == "tool"},
                    "wrong contrasts",
                )
                check(row["rolled_back"] and row["new_request"] == "21:35", "readback failed")
                prefix = ("--state", location / kind)
                report = invoke(*prefix, "show", row["experiment"])
                check(report["verdict"] == "verified" and report["diff"], "no verified diff")
                history = invoke(*prefix, "history")
                check(
                    [r["kind"] for r in history] == ["initialize", "promote", "rollback"],
                    "unexpected events",
                )
                check(
                    history[0]["config"] == history[-1]["config"] != history[1]["config"],
                    "no restoration",
                )
                check(
                    report["candidate"] == history[1]["release"]
                    and history[1]["ref"] == row["experiment"],
                    "lost experiment linkage",
                )
                seen = set()
                for group, n in (("incident", 1), ("fresh", 2), ("protected", 2), ("later", 1)):
                    trials = report["checks"][group]["rows"]
                    check(len(trials) == n, "incorrect test count")
                    for t in trials:
                        check(
                            t["before"]["pass"] == (group == "protected") and t["after"]["pass"],
                            "bad outcome",
                        )
                        request = t["after"]["request"]
                        check(
                            request == t["before"]["request"] and request not in seen,
                            "mismatched request",
                        )
                        seen.add(request)
                # Save no machine paths, user identity or database, only public observations.
                receipts.append(
                    {
                        "repeat": attempt + 1,
                        "diagnosis": row["diagnosis"],
                        "scenario": kind,
                        "before": history[0]["release"],
                        "candidate": history[1]["release"],
                        "restored": history[2]["release"],
                        "probe": probe,
                        "checks": report["checks"],
                        "patch": row["patch"],
                        "new_request": row["new_request"],
                        "diff": report["diff"],
                    }
                )
            print(
                f"Replay {attempt + 1}: both contrasts, fresh and protected checks, release and rollback passed",
                flush=True,
            )
    text = json.dumps(receipts, indent=2, sort_keys=True) + "\n"
    print("Evidence SHA-256", hashlib.sha256(text.encode()).hexdigest())
    if args.output:
        args.output.write_text(text)


if __name__ == "__main__":
    main()
