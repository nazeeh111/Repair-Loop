"""Private controller. Input validation, isolated executions and independent grades."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from .application import configuration, request
from .core import (
    Refusal,
    canonical,
    digest,
    fields,
    fingerprint,
    integer,
    loads,
    name,
    require,
    text,
)

COHORTS = ("incident", "fresh", "protected", "later")
OBJECTIVE = "exact-answer-v1"


def validate_suite(suite):
    fields(suite, ("app", "objective", "dataset", "feedback", *COHORTS))
    name(suite["app"])
    name(suite["dataset"])
    text(suite["feedback"], 2000)
    require(suite["objective"] == OBJECTIVE, "unsupported objective")
    distinct, queries = set(), set()
    for cohort in COHORTS:
        rows = suite[cohort]
        require(type(rows) is list, "invalid cohort")
        if cohort == "incident":
            require(len(rows) == 1, "one failing incident required")
        else:
            integer(len(rows), 2 if cohort != "later" else 1, 64)
        for row in rows:
            fields(row, ("input", "expected"))
            data = request(row["input"])
            if row["expected"] is not None:
                text(row["expected"], 1024)
            key = digest(data)
            question = " ".join(data["query"].casefold().split())
            require(
                key not in distinct and question not in queries, "repeated request across checks"
            )
            distinct.add(key)
            queries.add(question)
    return suite


def validate_observation(trace):
    fields(trace, ("request", "release", "trace", "response", "retrieved", "calls", "miss"))
    for k in ("request", "release", "trace", "response"):
        fingerprint(trace[k])
    integer(trace["retrieved"], 0, 128)
    integer(trace["calls"], 0, 512)
    require(type(trace["miss"]) is bool)
    return trace


def isolated(data, config, *, cache=None):
    payload = canonical({"config": configuration(config), "request": request(data), "cache": cache})
    with tempfile.TemporaryDirectory(prefix="trial-") as directory:
        try:
            process = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-B",
                    str(Path(__file__).with_name("worker.py").resolve()),
                ],
                input=payload.encode(),
                cwd=directory,
                env={},
                capture_output=True,
                timeout=30,
                check=True,
                close_fds=True,
            )
            return loads(process.stdout)
        except (OSError, subprocess.SubprocessError):
            raise Refusal("trial did not complete") from None


def grade(expected, output):
    """The only supported objective. Explicitly distinguishes missing from empty."""
    return type(expected) is type(output) and expected == output


def receipt(row, config, result):
    fields(result, ("output", "trace"))
    trace = result["trace"]
    return {
        "request": digest(row["input"]),
        "release": digest(config),
        "response": digest(result["output"]),
        "trace": digest(trace),
        "retrieved": len(trace["retrieved"]),
        "calls": len(trace["calls"]),
        "miss": result["output"] is None,
        "pass": grade(row["expected"], result["output"]),
    }


def score(rows):
    require(bool(rows), "empty evaluation")
    return {
        "n": len(rows),
        "passed": sum(r["pass"] for r in rows),
        "pass": all(r["pass"] for r in rows),
    }
