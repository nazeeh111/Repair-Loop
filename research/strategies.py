"""Decision rules receive only the public case, development bank and budgeted tests."""

from __future__ import annotations

from difflib import SequenceMatcher
from functools import lru_cache

from repair_loop import planner
from repair_loop.application import CHOICES, EXPAND, FOCUS, REF, transform
from repair_loop.core import canonical, require

POLICIES = (
    "repair",
    "cold",
    "bank-only",
    "direct",
    "nearest",
    "nearest-probe",
    "agent",
    "langfuse",
    "script",
    "gepa",
)


def bank_order(case, bank):
    """Nearest successful incident, with the same features as the weighted bank."""
    current = set(planner.features(case))

    def sim(row):
        other = set(row["features"])
        text = SequenceMatcher(None, case["input"]["query"].lower(), row["query"].lower()).ratio()
        return len(current & other) / len(current | other) + 0.1 * text

    neighbors = sorted((r for r in bank if r["pass"]), key=sim, reverse=True)
    keys = list(dict.fromkeys(canonical(r["patch"]) for r in neighbors))
    return sorted(
        planner.local(case),
        key=lambda a: keys.index(canonical(a)) if canonical(a) in keys else len(keys),
    )


def agent_order(case):
    """Goal-directed, model-based diagnosis over the complete trace.

    Walk backwards from records containing the requested answer to document
    identifiers. Infer an operation and rank, then test in the real application.
    Prefer capacity headroom. Do not run hidden or free candidate executions.
    """
    data = case["input"]
    trace = case["execution"]["trace"]
    wanted = {
        key: n
        for n, page in enumerate(data["pages"], 1)
        for key, value in page.items()
        if value == case["expected"]
    }
    priority = []

    def recommend(k, v):
        priority.append({k: v})

    for doc_id in trace["retrieved"]:
        doc = data["documents"][doc_id]
        if doc["key"] in wanted and wanted[doc["key"]] > case["config"]["tool.pages"]:
            recommend("tool.pages", 4)
        if doc["ref"] in wanted:
            recommend("skill", REF)
        for op in CHOICES["code.argument"][1:]:
            if transform(doc["key"], op) in wanted:
                recommend("code.argument", op)
    for idx, doc in enumerate(data["documents"]):
        if doc["key"] not in wanted:
            continue
        if idx in trace["ranking"] and idx not in trace["retrieved"]:
            if case["execution"]["output"] is None:
                recommend("retrieval.depth", 8)
            if data["entity"].casefold() == doc["title"].casefold():
                recommend("prompt", FOCUS)
            recommend("retrieval.rank", "exact")
            recommend("retrieval.rank", "idf")
        if idx not in trace["ranking"]:
            if data.get("synonyms") == doc["title"]:
                recommend("prompt", EXPAND)
            if not data["query"].isascii():
                recommend("retrieval.tokens", "fold")
            recommend("retrieval.tokens", "words")
            recommend("prompt", FOCUS)
    return sorted(
        planner.local(case), key=lambda p: priority.index(p) if p in priority else len(priority)
    )


def scripted(case):
    """Runbook ordered by observable symptoms, with fallbacks."""
    f = set(planner.features(case))
    rules = [
        ("empty", "retrieval.tokens", "words"),
        ("unicode", "retrieval.tokens", "fold"),
        ("escaped", "code.argument", "unquote(key)"),
        ("spaces", "code.argument", "strip(key)"),
        ("lower", "code.argument", "upper(key)"),
        ("zeros", "code.argument", "integer(key)"),
        ("partial", "tool.pages", 4),
        ("alternate", "skill", REF),
        ("cut", "retrieval.depth", 4),
        ("wrong", "retrieval.rank", "exact"),
        ("aliases", "prompt", EXPAND),
    ]
    choices = [{k: v} for flag, k, v in rules if flag in f]
    return sorted(case["actions"], key=lambda p: choices.index(p) if p in choices else len(choices))


@lru_cache(maxsize=1)
def native():
    """Use the actual SDK's local experiment runner. No egress or real credentials."""
    import httpx
    from langfuse import Langfuse

    client = httpx.Client(transport=httpx.MockTransport(deny), trust_env=False)
    return Langfuse(
        public_key="offline",
        secret_key="offline",
        base_url="http://127.0.0.1:9",
        tracing_enabled=False,
        httpx_client=client,
    )


def deny(_request):
    raise RuntimeError("unexpected call from local experiment")


def experiment(case, bench, order):
    """Sweep proposals with Langfuse task/evaluator pairs on a two-row local dataset."""
    from langfuse.experiment import Evaluation

    client = native()
    data = [{"input": i, "expected_output": row["expected"]} for i, row in enumerate(bench.visible)]
    for patch in order:

        def task(*, item, action=patch, **_):
            return bench.test(action, item["input"], reuse=True)["output"]

        def evaluate(*, output, expected_output, **_):
            return Evaluation(name="exact", value=int(output == expected_output))

        n = min(bench.remaining, len(data))
        result = client.run_experiment(
            name="edit sweep",
            run_name="trial-" + str(len(bench.log)),
            data=data[:n],
            task=task,
            evaluators=[evaluate],
            max_concurrency=1,
        )
        require(len(result.item_results) == n, "missing SDK evaluator result")
        grades = [item.evaluations[0].value for item in result.item_results]
        require(grades == [int(p["pass"]) for p in bench.log[-n:]], "SDK and controller disagree")
        bench.native.append({"patch": patch, "grades": grades})
        if all(grades):
            return patch
        if not bench.remaining:
            break
    return None


def reflection(case, outcome):
    trace = outcome["trace"]
    if not trace["ranking"]:
        return "No matches. Change query wording or tokenization.", ("prompt", "retrieval.tokens")
    if outcome["output"] is not None:
        return "Another answer won. Correct selection before widening.", (
            "retrieval.rank",
            "prompt",
            "skill",
        )
    if len(trace["ranking"]) > len(trace["retrieved"]):
        return "A document was excluded. Inspect depth and lookup format.", (
            "retrieval.depth",
            "code.argument",
            "skill",
        )
    return "Every call missed. Test argument binding and pagination.", (
        "code.argument",
        "tool.pages",
        "skill",
    )


def evolve(case, bench):
    """Discrete GEPA-style search. Feedback guides mutation from example-wise winners.

    This is a deterministic finite-language adaptation, not the GEPA package.
    One edit is allowed, so recombination replaces the previously edited field.
    """
    order = planner.local(case)
    pool = []
    keep = None
    while bench.remaining:
        if pool:
            best = [max(x["scores"][i] for x in pool) for i in range(2)]
            frontier = [
                x
                for x in pool
                if any(x["scores"][i] == best[i] for i in range(2))
                and not any(
                    all(y >= z for y, z in zip(r["scores"], x["scores"]))
                    and r["scores"] != x["scores"]
                    for r in pool
                )
            ]
            parent = frontier[(len(pool) - 1) % len(frontier)]
            msg, targets = reflection(case, parent["miss"])
            bench.notes.append(
                {"parent": parent["patch"], "reflection": msg, "frontier": len(frontier)}
            )
            order = sorted(order, key=lambda p: next(iter(p)) not in targets)
        action = order.pop(0)
        scores, miss = [], None
        for i in range(min(2, bench.remaining)):
            response = bench.test(action, i, reuse=True)
            scores.append(int(response["pass"]))
            if not response["pass"]:
                miss = response
        if all(scores):
            return action
        if scores[0] and keep is None:
            keep = action
        pool.append({"patch": action, "scores": scores, "miss": miss})
    return keep


def decide(method, case, bank, bench, preference=None):
    if method in ("direct", "bank-only", "nearest"):
        if method == "nearest":
            return bank_order(case, bank)[0], None
        return planner.local(case, bank if method == "bank-only" else ())[0], None
    if method in ("repair", "cold", "nearest-probe", "no-cache"):
        order = (
            bank_order(case, bank)
            if method == "nearest-probe"
            else planner.local(case, () if method == "cold" else bank)
        )

        def observe(patch):
            return {"pass": bench.test(patch, 0, reuse=method != "no-cache")["pass"]}

        result = planner.diagnose(case, observe, bench.remaining, lambda _: order)
        return result["patch"], next(iter(result["patch"])) if result["patch"] else None
    if method == "direct-sweep":
        for action in agent_order(case):
            values = [
                bench.test(action, i, reuse=True)["pass"] for i in range(min(2, bench.remaining))
            ]
            if all(values):
                return action, None
            if not bench.remaining:
                return None, None
    if method == "langfuse":
        return experiment(case, bench, agent_order(case)), None
    if method == "gepa":
        return evolve(case, bench), None
    if method == "script":
        for patch in scripted(case)[: bench.remaining]:
            if bench.test(patch, 0, reuse=True)["pass"]:
                return patch, None
        return None, None
    require(method in ("agent", "qwen-agent"))
    queue = agent_order(case)
    if preference is not None:
        queue.remove(preference)
        queue.insert(0, preference)
    while bench.remaining and queue:
        action = queue.pop(0)
        result = bench.test(action, 0, reuse=True)
        if result["pass"]:
            return action, next(iter(action))
        message, components = reflection(case, result)
        bench.notes.append({"after": action, "reflection": message})
        queue.sort(key=lambda p: next(iter(p)) not in components)
    return None, None
