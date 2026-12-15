"""A deterministic, offline document-to-tool application with a finite edit language.

The only executable implementation is this reviewed module. A candidate is data.
No candidate-supplied source, regular expressions, templates or tool endpoints run.
"""

from __future__ import annotations

import difflib
import json
import math
import re
from collections import Counter
from urllib.parse import unquote

from .core import digest, fields, require, text

QUERY = "Search with the complete question."
FOCUS = "Search with the named entity."
EXPAND = "Search with the question and the supplied synonyms."
KEY = "Pass the document key to lookup."
REF = "Pass the document reference to lookup."

# Code changes are replacements of one typed instruction in the adapter program.
CHOICES = {
    "prompt": (QUERY, FOCUS, EXPAND),
    "skill": (KEY, REF),
    "retrieval.depth": (1, 2, 4, 8),
    "retrieval.tokens": ("space", "words", "fold"),
    "retrieval.rank": ("overlap", "idf", "exact"),
    "tool.pages": (1, 2, 4),
    "code.argument": (
        "key",
        "strip(key)",
        "upper(key)",
        "unquote(key)",
        "integer(key)",
        "lower(key)",
    ),
}
DEFAULT = {key: values[0] for key, values in CHOICES.items()}
CAUSE = {
    "prompt": "query formulation",
    "skill": "tool argument source",
    "retrieval.depth": "candidate truncation",
    "retrieval.tokens": "token mismatch",
    "retrieval.rank": "ranking",
    "tool.pages": "incomplete pagination",
    "code.argument": "argument encoding",
}


def configuration(values):
    fields(values, CHOICES)
    for key, value in values.items():
        require(
            type(value) is type(CHOICES[key][0]) and value in CHOICES[key], "unapproved asset value"
        )
    return dict(values)


def apply(base, patch, allowed, limit=1):
    configuration(base)
    require(type(patch) is dict and 0 < len(patch) <= limit, "edit limit exceeded")
    require(patch.keys() <= set(allowed) <= CHOICES.keys(), "edit outside grant")
    result = configuration(base | patch)
    require(all(result[k] != base[k] for k in patch), "unchanged edit")
    return result


def versions(config):
    return {k: digest({k: v}) for k, v in configuration(config).items()}


def diff(base, result):
    def lines(obj):
        return (json.dumps(configuration(obj), indent=2, sort_keys=True) + "\n").splitlines(True)

    return "".join(
        difflib.unified_diff(lines(base), lines(result), "active.json", "candidate.json", n=2)
    )


def request(data):
    fields(data, ("query", "entity", "documents", "pages"), ("synonyms", "backend"))
    require(data.get("backend", "lookup") in ("lookup", "tickets", "archive"), "unknown backend")
    text(data["query"])
    text(data["entity"], 128)
    if "synonyms" in data:
        text(data["synonyms"])
    docs, pages = data["documents"], data["pages"]
    require(type(docs) is list and 0 < len(docs) <= 128, "invalid index")
    for doc in docs:
        fields(doc, ("title", "key", "ref"))
        text(doc["title"], 1024)
        text(doc["key"], 128)
        text(doc["ref"], 128)
    require(type(pages) is list and 0 < len(pages) <= 4, "invalid tool pages")
    seen = set()
    for page in pages:
        require(
            type(page) is dict and len(page) <= 128 and not seen.intersection(page),
            "invalid tool records",
        )
        for key, value in page.items():
            text(key, 128)
            text(value, 1024)
        seen.update(page)
    return data


def tokens(s, mode):
    if mode == "space":
        return set(s.lower().split())
    if mode == "fold":
        import unicodedata

        s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    return set(re.findall(r"[^\W_]+", s.casefold()))


def ranking(data, config):
    query = {
        QUERY: data["query"],
        FOCUS: data["entity"],
        EXPAND: data["query"] + " " + data.get("synonyms", ""),
    }[config["prompt"]]
    mode = config["retrieval.tokens"]
    terms = tokens(query, mode)
    docs = [tokens(d["title"], mode) for d in data["documents"]]
    df = Counter(t for words in docs for t in words)

    def score(words):
        common = words & terms
        if config["retrieval.rank"] == "idf":
            return round(
                math.fsum(math.log((len(docs) + 1) / (df[t] + 0.5)) for t in sorted(common)), 6
            )
        if config["retrieval.rank"] == "exact":
            return len(common) / max(1, len(words | terms))
        return len(common)

    scores = [score(words) for words in docs]
    order = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i])
    return order, scores


def transform(key, code):
    if code == "integer(key)":
        return str(int(key)) if key.isascii() and key.isdigit() else key
    return {
        "key": str,
        "upper(key)": str.upper,
        "lower(key)": str.lower,
        "strip(key)": str.strip,
        "unquote(key)": unquote,
    }[code](key)


RANK_INPUTS = ("prompt", "retrieval.tokens", "retrieval.rank")


def prefix(data, config, trace):
    """Freeze only the ranking computed by the trusted controller on the control."""
    return {
        "binding": digest([data, [config[k] for k in RANK_INPUTS]]),
        "ranking": trace["ranking"],
        "scores": trace["scores"],
    }


def reusable(cache, data, config):
    return cache is not None and cache["binding"] == digest(
        [data, [config[k] for k in RANK_INPUTS]]
    )


def execute(data, config, *, cache=None):
    """Plain JSON execution result. The host alone computes grades."""
    request(data)
    configuration(config)
    if data.get("backend", "lookup") != "lookup":
        from .backends import run

        return run(data, config, cache if reusable(cache, data, config) else None)
    if reusable(cache, data, config):
        order, scores = cache["ranking"], cache["scores"]
    else:
        order, scores = ranking(data, config)
    chosen = order[: config["retrieval.depth"]]
    attempts = []
    answer = None
    for idx in chosen:
        doc = data["documents"][idx]
        raw = doc["key" if config["skill"] == KEY else "ref"]
        argument = transform(raw, config["code.argument"])
        for number, page in enumerate(data["pages"][: config["tool.pages"]], start=1):
            answer = page.get(argument)
            attempts.append(
                {"document": idx, "page": number, "argument": argument, "hit": answer is not None}
            )
            if answer is not None:
                break
        if answer is not None:
            break
    return {
        "output": answer,
        "trace": {"ranking": order, "scores": scores, "retrieved": chosen, "calls": attempts},
    }


def observe(data, config):
    result = execute(data, config)
    trace = result["trace"]
    return {
        "request": digest(data),
        "release": digest(config),
        "response": digest(result["output"]),
        "trace": digest(trace),
        "retrieved": len(trace["retrieved"]),
        "calls": len(trace["calls"]),
        "miss": result["output"] is None,
    }
