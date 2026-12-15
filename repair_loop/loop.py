"""The workbench orchestration. Evidence is scoped to an exact local release epoch."""

from __future__ import annotations

import sys

from . import knowledge, planner, recordings
from .application import apply, diff, execute, prefix, reusable, versions
from .checks import COHORTS, isolated, receipt, score, validate_suite
from .core import canonical, digest, require, revision
from .ledger import Ledger


def binding(suite, trace, head, grant, prior=None):
    validate_suite(suite)
    observation = recordings.validate(trace, head["environment"])
    require(head["app"] == suite["app"] == grant["app"], "application mismatch")
    require(
        observation["release"] == head["release"]
        and observation["request"] == digest(suite["incident"][0]["input"]),
        "trace mismatch",
    )
    return {
        "app": head["app"],
        "head": head["hash"],
        "release": head["release"],
        "grant": digest(grant),
        "dataset": digest(suite),
        "prior": prior,
        "feedback": digest(suite["feedback"]),
        "objective": digest(suite["objective"]),
        "runtime": revision(),
        "interpreter": list(sys.version_info[:3]),
        "trace": digest(trace),
        "source": trace.get("recording"),
        "environment": "replay",
        "source_environment": head["environment"],
    }


def input_marks(data):
    return [digest(data), digest(["query", " ".join(data["query"].casefold().split())])]


def prepare(store, suite, trace):
    head, grant = store.snapshot()
    context = binding(suite, trace, head, grant, knowledge.key(store))
    row = suite["incident"][0]
    base = head["config"]
    store.expose(input_marks(row["input"]))
    # Reconstruct only the visible trace for the provider. The worker verifies it independently.
    public = planner.public_case(
        row["input"], execute(row["input"], base), row["expected"], base, grant["edit"]
    )
    return context, public


def proposal(store, suite, trace):
    context, case = prepare(store, suite, trace)
    return planner.handoff(case, digest(context))


def investigate(store: Ledger, suite, trace, reply=None, provider=None):
    """Run checks once per binding. Interruption is safe between any two trials."""
    from .core import loads

    suite, trace = loads(canonical(suite)), loads(canonical(trace))
    ctx, case = prepare(store, suite, trace)
    head, grant = store.snapshot()
    require(ctx == binding(suite, trace, head, grant, knowledge.key(store)), "workspace changed")
    base = head["config"]
    require(reply is None or provider is None, "select one provider")
    if reply is not None:
        actions = planner.returned(case, planner.handoff(case, digest(ctx)), reply)
        source = "handoff"
    else:
        bank = knowledge.attached(store)
        require(ctx["prior"] == (bank["digest"] if bank else None), "prior evidence changed")
        if provider is None:
            source = "weighted" if bank else "local"
            actions = planner.local(case, bank["entries"] if bank else ())
        else:
            source = "custom"
            actions = planner.check_order(case, provider(loads(canonical(case))))
    actions = loads(canonical(actions))
    run = digest([ctx, source, actions])
    report = {
        "run": run,
        "context": ctx,
        "provider": source,
        "order": actions,
        "features": planner.features(case),
        "base_assets": versions(base),
        "verdict": "keep",
        "checks": {},
    }

    def test(config, group, index, role):
        row = suite[group][index]
        slot = digest([digest(config), group, index, role])

        def compute():
            if role == "probe":
                cache = prefix(row["input"], base, case["execution"]["trace"])
                observed = isolated(row["input"], config, cache=cache)
                return receipt(row, config, observed) | {
                    "reused_ranking": reusable(cache, row["input"], config)
                }
            return receipt(row, config, isolated(row["input"], config))

        return store.trial(run, slot, compute)

    control = test(base, "incident", 0, "control")
    require(not control["pass"], "incident already passes")
    observation = recordings.validate(trace)
    require({k: control[k] for k in observation} == observation, "recording does not reproduce")
    report["control"] = control

    def probe(patch):
        return test(apply(base, patch, grant["edit"]), "incident", 0, "probe")

    diagnosis = planner.diagnose(case, probe, grant["budget"], provider=lambda _: actions)
    report["diagnosis"] = diagnosis
    if diagnosis["patch"] is None:
        return store.save(report)

    candidate = apply(base, diagnosis["patch"], grant["edit"])
    report.update(
        candidate=digest(candidate),
        candidate_assets=versions(candidate),
        diff=diff(base, candidate),
    )
    # Lock the change before evaluating any held request. No feedback loop from the verifier.
    report["held"] = [
        mark
        for group in ("fresh", "later")
        for row in suite[group]
        for mark in input_marks(row["input"])
    ]
    store.lock_verification(head["hash"], report["candidate"], report["held"])
    for group in COHORTS:
        rows = []
        for i in range(len(suite[group])):
            before = test(base, group, i, "baseline")
            after = test(candidate, group, i, "verify")
            rows.append({"before": before, "after": after})
        report["checks"][group] = {
            "rows": rows,
            "before": score([r["before"] for r in rows]),
            "after": score([r["after"] for r in rows]),
        }
    checks = report["checks"]
    valid = (
        checks["protected"]["before"]["pass"]
        and all(checks[g]["after"]["pass"] for g in COHORTS)
        and not checks["fresh"]["before"]["pass"]
    )
    require(
        ctx == binding(suite, trace, *store.snapshot(), knowledge.key(store)),
        "evidence changed during experiment",
    )
    report["verdict"] = "verified" if valid else "keep"
    return store.save(report)


def promote(store, suite, trace, experiment):
    head, grant = store.snapshot()
    if head["kind"] == "promote" and head["ref"] == experiment:
        return head
    return store.promote(experiment, binding(suite, trace, head, grant, knowledge.key(store)))
