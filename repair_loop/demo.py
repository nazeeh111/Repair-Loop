"""Reproducible, independent local release rehearsals."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from .application import DEFAULT, execute, observe
from .checks import OBJECTIVE, grade
from .core import require
from .ledger import Ledger
from .loop import investigate, promote

KINDS = ("retrieval", "tool")


def fixtures(kind):
    require(kind in KINDS, "unknown scenario")

    def example(place, key, time, protected=False, service="ferry"):
        title = f"{place} {service}"
        topic = f"{title} departure"
        alias = key if protected or kind == "retrieval" else key.replace("/", "%2F")
        match = {"title": title, "key": alias, "ref": alias}
        stub = {"title": topic, "key": "OLD%2FSTUB", "ref": "OLD%2FSTUB"}
        # Same visible question and response. One catalog ranks an obsolete listing
        # first. The other carries escaped tool arguments from its feed.
        docs = (
            [stub, match]
            if kind == "retrieval" and not protected
            else [match, {"title": service, "key": "INFO", "ref": "INFO"}]
        )
        return {
            "input": {"query": topic, "entity": place, "documents": docs, "pages": [{key: time}]},
            "expected": time,
        }

    suite = {
        "app": "departures-" + kind,
        "objective": OBJECTIVE,
        "dataset": "departures-1",
        "feedback": "The departure board shows no record for North Pier.",
        "incident": [example("North Pier", "NP/12", "07:40")],
        "fresh": [
            example("Harbor East", "HE/71", "12:15"),
            example("West Point", "WP/20", "17:55", service="launch"),
        ],
        "protected": [
            example("Cliff Bay", "CB42", "08:10", True),
            example("Lake End", "X/19", "10:20", True),
        ],
        "later": [example("South Quay", "SQ/99", "19:30", service="shuttle")],
    }
    grant = {
        "app": suite["app"],
        "environment": "replay",
        "promote": True,
        "rollback": True,
        "budget": 4,
        "edit": ["retrieval.depth", "code.argument"],
    }
    return suite, grant, observe(suite["incident"][0]["input"], DEFAULT)


def rehearse(root, kind, undo=True):
    suite, grant, trace = fixtures(kind)
    ledger = Ledger.create(root, DEFAULT, grant)
    report = investigate(ledger, suite, trace)
    require(report["verdict"] == "verified", "demo failed verification")
    released = promote(ledger, suite, trace, report["id"])
    # Actually consume the released configuration on a request outside the test set.
    new_input = {
        "query": "Old Dock waterbus departure",
        "entity": "Old Dock",
        "documents": [
            {
                "title": "Old Dock waterbus",
                "key": "OD%2F8" if kind == "tool" else "OD/8",
                "ref": "slot",
            }
        ],
        "pages": [{"OD/8": "21:35"}],
    }
    if kind == "retrieval":
        new_input["documents"].insert(
            0, {"title": new_input["query"], "key": "OLD", "ref": "archive"}
        )
    after = execute(new_input, ledger.history()[-1]["config"])["output"]
    require(grade("21:35", after), "released pointer failed first use")
    result = {
        "scenario": kind,
        "experiment": report["id"],
        "symptom": "NO_RECORD",
        "diagnosis": report["diagnosis"]["explanation"],
        "patch": report["diagnosis"]["patch"],
        "probes": [{"patch": t["patch"], "pass": t["pass"]} for t in report["diagnosis"]["tests"]],
        "checks": {g: item["after"] for g, item in report["checks"].items()},
        "release": released["hash"],
        "new_request": after,
    }
    if undo:
        restored = ledger.rollback(released["hash"])
        require(
            restored["config"] == DEFAULT
            and execute(new_input, ledger.history()[-1]["config"])["output"] is None,
            "rollback did not restore behavior",
        )
        result["rolled_back"] = True
    return result


def demo(root=None, undo=True):
    if root is None:
        require(undo, "provide a directory to keep releases")
        with TemporaryDirectory() as tmp:
            return demo(tmp)
    return [rehearse(Path(root) / kind, kind, undo) for kind in KINDS]
