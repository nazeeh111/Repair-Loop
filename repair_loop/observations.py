"""Descriptive staging and production observations never enter the trial cache."""

from __future__ import annotations

from . import recordings
from .checks import grade
from .core import digest, loads, require


def record(store, trace, actual, expected):
    head, grant = store.snapshot()
    source = trace.get("recording") if isinstance(trace, dict) else None
    trace = recordings.validate(trace, head["environment"])
    require(
        trace["response"] == digest(actual)
        and trace["release"] == head["release"]
        and trace["miss"] is (actual is None),
        "observation does not match workspace and output",
    )
    require(
        type(actual) in (str, type(None)) and type(expected) in (str, type(None)),
        "expected a string or null",
    )
    evidence = {
        "app": grant["app"],
        "environment": grant["environment"],
        "head": head["hash"],
        "source": "operator-observation",
        "reference": source,
        "trace": trace,
        "expected": digest(expected),
        "pass": grade(expected, actual),
    }
    intent = {"kind": "observation", "entry": evidence}
    key, _ = store.reserve(intent)
    store.confirm(key, intent)
    return evidence | {"id": key}


def list_records(store):
    head, _ = store.snapshot()
    results = []
    with store.transaction() as db:
        for key, text in db.execute(
            "SELECT id,body FROM effects WHERE state='confirmed' ORDER BY rowid"
        ):
            entry = loads(text)
            require(key == digest(entry), "event diverged")
            if entry.get("kind") == "observation":
                evidence = entry["entry"]
                require(
                    evidence["environment"] == head["environment"]
                    and evidence["app"] == head["app"],
                    "observation belongs to another environment",
                )
                results.append(evidence | {"id": key, "current": head["hash"] == evidence["head"]})
    return results
