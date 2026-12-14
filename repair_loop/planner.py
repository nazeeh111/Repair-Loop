"""Local proposal strategies. Only visible development data enters this module."""

from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher
from typing import Protocol
from urllib.parse import unquote

from .application import CAUSE, CHOICES, EXPAND, FOCUS, KEY, QUERY, REF, apply
from .core import canonical, digest, fields, require


class Provider(Protocol):
    def __call__(self, public: dict) -> list[dict]:
        """Order the finite interventions. Returned data never authorizes effects."""
        ...


def menu(base, allowed):
    return [{k: v} for k in CHOICES if k in allowed for v in CHOICES[k] if base[k] != v]


def public_case(data, result, expected, config, allowed):
    """Complete application trace, visible target and edit rights. No hidden rows."""
    return {
        "input": data,
        "execution": result,
        "expected": expected,
        "config": config,
        "actions": menu(config, allowed),
    }


def features(case):
    trace = case["execution"]["trace"]
    observation = ["miss" if case["execution"]["output"] is None else "wrong"]
    if not trace["ranking"]:
        observation += ["empty"]
    if len(trace["retrieved"]) < len(trace["ranking"]):
        observation += ["cut"]
    data = case["input"]
    if len(data["pages"]) > case["config"]["tool.pages"]:
        observation += ["partial"]
    if data.get("synonyms"):
        observation += ["aliases"]
    if any(c in data["query"] for c in "-_/.,:?!"):
        observation += ["punct"]
    if not data["query"].isascii():
        observation += ["unicode"]
    for call in trace["calls"]:
        value = call["argument"]
        doc = data["documents"][call["document"]]
        if doc["ref"] != doc["key"]:
            observation += ["alternate"]
        if value.strip() != value:
            observation += ["spaces"]
        if unquote(value) != value:
            observation += ["escaped"]
        if value.startswith("0"):
            observation += ["zeros"]
        if value.islower():
            observation += ["lower"]
        if value.isupper():
            observation += ["upper"]
    return sorted(set(observation))


def prior(case, bank):
    """Count validated repairs among neighbors, discounting failed interventions."""
    f = set(features(case))
    result = Counter()
    for row in bank:
        neighbor = set(row["features"])
        similarity = len(neighbor & f) / len(neighbor | f)
        if similarity >= 0.45:
            result[canonical(row["patch"])] += similarity**4 * (1 if row["pass"] else -0.25)
    return result


def nearest(case, bank):
    query = case["input"]["query"].lower()
    rows = sorted(
        (row for row in bank if row["pass"]),
        key=lambda x: -SequenceMatcher(None, query, x["query"].lower()).ratio(),
    )
    return list(dict.fromkeys(canonical(row["patch"]) for row in rows))


def local(case, bank=()):
    """Trace features prioritize reversible, single-component changes."""
    flags = set(features(case))
    weights = prior(case, bank)
    hints = []
    if "spaces" in flags:
        hints.append("strip(key)")
    if "escaped" in flags:
        hints.append("unquote(key)")
    if "zeros" in flags:
        hints.append("integer(key)")
    if "unicode" in flags:
        hints.append("fold")
    if "punct" in flags:
        hints.append("words")
    if "alternate" in flags:
        hints.append(REF if case["config"]["skill"] == KEY else KEY)
    if "partial" in flags:
        hints.extend([("tool.pages", 2), ("tool.pages", 4)])
    if "cut" in flags:
        hints.extend([("retrieval.depth", 2), ("retrieval.depth", 4), ("retrieval.depth", 8)])
    if "lower" in flags:
        hints.append("upper(key)")
    if "upper" in flags:
        hints.append("lower(key)")
    if "aliases" in flags:
        hints.append(EXPAND)
    hints.extend([FOCUS, "idf", "exact", QUERY])

    def priority(patch):
        key, val = next(iter(patch.items()))
        target = (key, val) if type(val) is int else val
        rank = hints.index(target) if target in hints else len(hints)
        return rank - 3 * min(2, weights[canonical(patch)])

    return sorted(case["actions"], key=priority)


def distinct_first(actions):
    first, rest, seen = [], [], set()
    for action in actions:
        field = next(iter(action))
        (rest if field in seen else first).append(action)
        seen.add(field)
    return first + rest


def check_order(case, proposals):
    require(
        type(proposals) is list and 0 < len(proposals) <= len(case["actions"]),
        "invalid provider response",
    )
    allowed = {next(iter(a)) for a in case["actions"]}
    for patch in proposals:
        apply(case["config"], patch, allowed)
    require(len({canonical(x) for x in proposals}) == len(proposals), "duplicate intervention")
    return proposals


def handoff(case, binding):
    """A minimal provider envelope suitable for an authorized external assistant."""
    data = {
        "features": features(case),
        "actions": case["actions"],
        "config": case["config"],
        "context": binding,
    }
    return {"binding": digest(data), **data}


def returned(case, envelope, response):
    fields(response, ("binding", "order"))
    require(response["binding"] == envelope["binding"], "stale provider response")
    order = response["order"]
    require(
        type(order) is list
        and all(type(i) is int and 0 <= i < len(case["actions"]) for i in order),
        "invalid proposal numbers",
    )
    return check_order(case, [case["actions"][i] for i in order])


def diagnose(case, probe, budget, provider=local):
    """Require a passing change and a tested, failing alternative on another field.

    Results are local contrasts. Untested explanations remain possible. If more than
    one tested field rescues the incident, the automatic release must abstain.
    """
    actions = distinct_first(check_order(case, provider(case)))
    tested = []
    for patch in actions[:budget]:
        outcome = probe(patch)
        tested.append({"patch": patch, **outcome})
        rescued = {next(iter(p["patch"])) for p in tested if p["pass"]}
        if len(rescued) > 1:
            return {"status": "ambiguous", "tests": tested, "patch": None}
        if rescued and any(not t["pass"] and next(iter(t["patch"])) not in rescued for t in tested):
            winner = next(t["patch"] for t in tested if t["pass"])
            return {
                "status": "separated",
                "tests": tested,
                "patch": winner,
                "explanation": CAUSE[next(iter(winner))],
            }
    return {"status": "insufficient", "tests": tested, "patch": None}
