"""Two held implementations, new case construction, no new fitting."""

from __future__ import annotations

from repair_loop.application import DEFAULT, execute
from repair_loop.checks import OBJECTIVE, validate_suite
from repair_loop.core import digest, require

SCENARIOS = {
    "tickets": [
        ("stale-index", "retrieval.depth"),
        ("diacritics", "retrieval.tokens"),
        ("short-title", "retrieval.rank"),
        ("in-house-name", "prompt"),
        ("linked-ticket", "skill"),
        ("suffix-id", "code.argument"),
        ("number-int", "code.argument"),
        ("overflow", "tool.pages"),
    ],
    "archive": [
        ("similarly-titled", "retrieval.depth"),
        ("reordered", "retrieval.tokens"),
        ("descriptive-query", "prompt"),
        ("digitized-title", "retrieval.tokens"),
        ("legacy-id", "skill"),
        ("percent-spaces", "code.argument"),
        ("canonical-case", "code.argument"),
        ("last-volume", "tool.pages"),
    ],
}


def build(backend, event, n):
    support = backend == "tickets"
    key = digest((backend, event, n))[:6].upper()
    anchor = ("case" if support else "folio") + key
    title = ("counter reset " if support else "Field notes ") + anchor
    answer = ("Waiting at desk " if support else "Reading room ") + str(int(key, 16) % 99 + 1)
    query = title
    ref = key
    target = key
    entity = anchor
    mapped = "x" + key
    synonym = "record"
    earlier = []
    page = 0
    stale = None
    protected = n in (4, 5, 6)
    if protected:
        mapped = key
        if n == 6:
            query = title + "  "
    elif event in ("stale-index", "similarly-titled"):
        earlier = [(query, "RETIRED" + str(i)) for i in range(2 if n in (7, 8) else 1)]
    elif event == "diacritics":
        query = "piñón" + key
        title = "pinon" + key
    elif event == "short-title":
        earlier = [(title + " archived reference manual", "OBSOLETE")]
        stale = "OBSOLETE"
    elif event == "in-house-name":
        query = "internal" + key
        synonym = title
    elif event in ("linked-ticket", "legacy-id"):
        mapped = key
        ref = "V1" + key
    elif event == "suffix-id":
        ref = key + "\t"
    elif event == "number-int":
        target = str(int(key, 16))
        ref = "000" + target
    elif event in ("overflow", "last-volume"):
        page = 1 if n < 7 else 3
    elif event == "reordered":
        query = anchor + " notes Field"
    elif event == "descriptive-query":
        query = "Can you find the following notebook in the central archives " + title
        entity = title
    elif event == "digitized-title":
        title = "aéíóúçñ" + key
        query = "aeioucn" + key
    elif event == "percent-spaces":
        target = "Box " + key
        ref = "Box%20" + key
    elif event == "canonical-case":
        target = "item-" + key.lower()
        ref = target.upper()
    else:
        raise ValueError("unknown transfer case")
    docs = [{"title": t, "key": k, "ref": k} for t, k in earlier]
    docs += [
        {"title": title, "key": ref, "ref": mapped},
        {"title": "Guide to bindings", "key": "INDEX", "ref": "R"},
    ]
    pages = [{"ID" + str(i): "other"} for i in range(page + 1)]
    pages[page][target] = answer
    if stale:
        pages[0][stale] = "closed"
    return {
        "input": {
            "backend": backend,
            "query": query,
            "entity": entity,
            "synonyms": synonym,
            "documents": docs,
            "pages": pages,
        },
        "expected": answer,
    }


def cases():
    for backend, events in SCENARIOS.items():
        for j, (event, cause) in enumerate(events):
            rows = [build(backend, event, i) for i in range(9)]
            suite = {
                "app": backend,
                "objective": OBJECTIVE,
                "dataset": f"evaluation-{j}",
                "feedback": "Incorrect record.",
                "incident": rows[:1],
                "fresh": rows[2:4],
                "protected": rows[4:7],
                "later": rows[7:],
            }
            validate_suite(suite)
            for i, r in enumerate(rows):
                predicted = execute(r["input"], DEFAULT)["output"]
                require(
                    (predicted == r["expected"]) == (i in (4, 5, 6)),
                    f"inconsistent {backend} case {j} row {i}",
                )
            yield {
                "id": f"transfer-{backend}-{j:02d}",
                "app": backend,
                "source": backend,
                "split": "transfer",
                "family": "retrieval" if j < 4 else "tool",
                "fault": event,
                "cause": cause,
                "suite": suite,
                "visible": rows[1],
            }
