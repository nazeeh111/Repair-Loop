"""Optional data-only priors. A prior can change test order, never a grade."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .application import CHOICES
from .core import digest, fields, fingerprint, read, require

FLAGS = frozenset(
    [
        "miss",
        "wrong",
        "empty",
        "cut",
        "partial",
        "aliases",
        "punct",
        "unicode",
        "alternate",
        "spaces",
        "escaped",
        "zeros",
        "lower",
        "upper",
        "target-key",
        "target-below-cut",
        "target-reference",
    ]
)


def schema():
    root = Path(__file__).parent
    return digest(
        {
            file: hashlib.sha256((root / file).read_bytes()).hexdigest()
            for file in ("planner.py", "application.py", "backends.py", "checks.py", "core.py")
        }
    )


def pack(examples):
    entries = []
    for item in examples:
        entries.append({name: item[name] for name in ("features", "patch", "pass")})
    body = {"schema": schema(), "entries": entries}
    return validate(body | {"digest": digest(body)})


def validate(bank):
    fields(bank, ("schema", "entries", "digest"))
    require(
        bank["schema"] == schema()
        and bank["digest"] == digest({"schema": bank["schema"], "entries": bank["entries"]}),
        "prior evidence is stale or damaged",
    )
    require(
        type(bank["entries"]) is list and 0 < len(bank["entries"]) <= 10000, "invalid bank size"
    )
    for item in bank["entries"]:
        fields(item, ("features", "patch", "pass"))
        patch = item["patch"]
        require(type(patch) is dict and len(patch) == 1 and type(item["pass"]) is bool)
        key, value = next(iter(patch.items()))
        require(
            key in CHOICES and type(value) is type(CHOICES[key][0]) and value in CHOICES[key],
            "invalid prior edit",
        )
        features = item["features"]
        require(
            type(features) is list
            and features
            and all(type(f) is str and f in FLAGS for f in features)
            and features == sorted(set(features)),
            "invalid prior features",
        )
    return bank


def attached(store):
    path = store.root / "knowledge.json"
    return validate(read(path)) if path.exists() else None


def key(store):
    bank = attached(store)
    return bank["digest"] if bank else None


def derive(store, experiments):
    """Export the results of locally reviewed development tests as advisory data."""
    require(len(experiments) == len(set(experiments)), "repeated development experiment")
    samples = []
    from .core import revision

    current = revision()
    for experiment in experiments:
        record = store.report(fingerprint(experiment))
        require(
            record["context"]["runtime"] == current
            and record["context"]["source_environment"] == "replay",
            "use current development replay evidence",
        )
        accepted = record["diagnosis"]["patch"]
        for test in record["diagnosis"]["tests"]:
            if test["pass"] and test["patch"] != accepted:
                continue
            samples.append(
                {
                    "features": record["features"],
                    "patch": test["patch"],
                    "pass": test["pass"] and record["verdict"] == "verified",
                }
            )
    return pack(samples)
