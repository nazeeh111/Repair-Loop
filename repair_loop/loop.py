"""The workbench orchestration. Evidence is scoped to an exact local release epoch."""

from __future__ import annotations

import sys

from . import planner
from .application import apply, diff, execute, versions
from .checks import COHORTS, isolated, receipt, score, validate_observation, validate_suite
from .core import canonical, digest, require, revision
from .ledger import Ledger


def binding(suite, trace, head, grant):
    validate_suite(suite)
    validate_observation(trace)
    require(head["app"] == suite["app"] == grant["app"], "application mismatch")
    require(
        trace["release"] == head["release"]
        and trace["request"] == digest(suite["incident"][0]["input"]),
        "trace mismatch",
    )
    return {
        "app": head["app"],
        "head": head["hash"],
        "release": head["release"],
        "grant": digest(grant),
        "dataset": digest(suite),
        "feedback": digest(suite["feedback"]),
        "objective": digest(suite["objective"]),
        "runtime": revision(),
        "interpreter": list(sys.version_info[:3]),
        "trace": digest(trace),
        "environment": "replay",
        "source_environment": head["environment"],
    }


def prepare(store, suite, trace):
    head, grant = store.snapshot()
    context = binding(suite, trace, head, grant)
    row = suite["incident"][0]
    base = head["config"]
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
    require(ctx == binding(suite, trace, head, grant), "workspace changed")
    base = head["config"]
    require(reply is None or provider is None, "select one provider")
    if reply is not None:
        actions = planner.returned(case, planner.handoff(case, digest(ctx)), reply)
        source = "handoff"
    else:
        source = "local" if provider is None else "custom"
        actions = planner.check_order(case, (provider or planner.local)(loads(canonical(case))))
    actions = loads(canonical(actions))
    run = digest([ctx, source, actions])
    report = {
        "run": run,
        "context": ctx,
        "provider": source,
        "order": actions,
        "base_assets": versions(base),
        "verdict": "keep",
        "checks": {},
    }

    def test(config, group, index, role):
        row = suite[group][index]
        slot = digest([digest(config), group, index, role])
        return store.trial(run, slot, lambda: receipt(row, config, isolated(row["input"], config)))

    control = test(base, "incident", 0, "control")
    require(not control["pass"], "incident already passes")
    require({k: control[k] for k in trace} == trace, "recording does not reproduce")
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
    require(ctx == binding(suite, trace, *store.snapshot()), "evidence changed during experiment")
    report["verdict"] = "verified" if valid else "keep"
    return store.save(report)


def promote(store, suite, trace, experiment):
    head, grant = store.snapshot()
    if head["kind"] == "promote" and head["ref"] == experiment:
        return head
    return store.promote(experiment, binding(suite, trace, head, grant))
