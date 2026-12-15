"""Two public library reports replayed locally; deliberately outside the injected panel.

The incident inputs are minimal examples from the linked reports. Additional
requests and acceptance rules are our own. No URL in these tests is fetched.
"""

from __future__ import annotations

import argparse
import hashlib
import platform
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from repair_loop.core import canonical, digest, require

RANK = "47aa3ddf8dc1ebeb7ef4e65f2b4536af44594099"
MODULE = "0de6c46a8d5a9ad63ff7034012cda1b296a12b7000fdee4479101375fdf62968"
SEARCH = {
    "incident": [(["hello world", "foo bar", "hello foo"], "hello", [0, 2])],
    "fresh": [
        (["red sea", "red sky", "blue sky"], "sky", [1, 2]),
        (["a mars", "b venus", "c earth", "d mars"], "mars", [0, 3]),
    ],
    "protected": [(["oak", "elm", "ash"], "elm", [1]), (["oak", "elm", "ash"], "pine", [])],
    "later": [(["left", "right"], "left", [0])],
}
WEB = {
    "incident": [
        ("http://www.example.com/", "this//double/path", "http://www.example.com/this//double/path")
    ],
    "fresh": [
        ("https://example.org/docs/", "a//b", "https://example.org/docs/a//b"),
        (
            "https://example.org/reports/",
            "v1///current?id=8",
            "https://example.org/reports/v1///current?id=8",
        ),
    ],
    "protected": [
        ("https://example.org/a/index", "../c", "https://example.org/c"),
        ("https://example.org/a/", "recent?q=one//two", "https://example.org/a/recent?q=one//two"),
        ("https://example.org/a", "/b", "https://example.org/b"),
    ],
    "later": [
        (
            "https://example.org/v2/docs/",
            "../test//index#about",
            "https://example.org/v2/test//index#about",
        )
    ],
}


def retrieval(docs, query, action):
    import rank_bm25 as bm

    ranker = bm.BM25Plus if action == "positive-idf" else bm.BM25Okapi
    words = query.casefold().split() if action == "casefold" else query.split()
    matrix = ranker([item.split() for item in docs])
    scores = [float(x) for x in matrix.get_scores(words)]
    # Contract: return every tied best document above zero. Pure OOV gives [].
    best = max(scores)
    hits = [i for i, x in enumerate(scores) if abs(x - best) < 1e-12 and x > 1e-12]
    return hits, {"scores": scores, "idf": {w: matrix.idf.get(w) for w in words}}


def path_join(base, reference, action):
    if action == "trim":
        reference = reference.strip()
    parts = urlsplit(reference)
    require(not parts.scheme and not parts.netloc, "relative examples only")
    if action == "keep-empty":
        # Mark interior empty components before resolution. Restore in the path only.
        sentinel = "__empty_segment__"
        while sentinel in base + reference:
            sentinel += "_"
        segments = parts.path.split("/")
        segments[1:-1] = [x or sentinel for x in segments[1:-1]]
        protected = urlunsplit(parts._replace(path="/".join(segments)))
        resolved = urlsplit(urljoin(base, protected))
        result = urlunsplit(resolved._replace(path=resolved.path.replace(sentinel, "")))
    else:
        result = urljoin(base, reference)
    return result, {"relative_path": parts.path, "result_path": urlsplit(result).path}


def reproduce(link, groups, function, rival, repair):
    start = time.perf_counter_ns()

    def test(row, action):
        result, trace = function(*row[:-1], action)
        return {
            "input": row[:-1],
            "expected": row[-1],
            "action": action,
            "output": result,
            "pass": result == row[-1],
            "trace": trace,
        }

    observed = [test(groups["incident"][0], choice) for choice in ("base", rival, repair)]
    require([x["pass"] for x in observed] == [False, False, True], "reported behavior changed")
    selected = observed[-1]["action"]
    checks = {
        group: [{"before": test(x, "base"), "after": test(x, selected)} for x in rows]
        for group, rows in groups.items()
    }
    undo = test(groups["incident"][0], "base")
    require(
        undo == observed[0] and all(x["before"]["pass"] for x in checks["protected"]),
        "control mismatch",
    )
    ok = all(x["after"]["pass"] for rows in checks.values() for x in rows)
    return {
        "issue": link,
        "contrast": observed,
        "checks": checks,
        "candidate": selected,
        "durable": ok,
        "calls": 4 + 2 * sum(map(len, groups.values())),
        "restored": undo,
        "elapsed_ns": time.perf_counter_ns() - start,
    }


def run():
    import rank_bm25 as bm

    require(
        hashlib.sha256(Path(bm.__file__).read_bytes()).hexdigest() == MODULE,
        "expected pinned rank-bm25 source",
    )
    return {
        "python": platform.python_version(),
        "rank_source": RANK,
        "code": digest(Path(__file__).read_text()),
        "retrieval": reproduce(
            "https://github.com/dorianbrown/rank_bm25/issues/50",
            SEARCH,
            retrieval,
            "casefold",
            "positive-idf",
        ),
        "tool": reproduce(
            "https://github.com/python/cpython/issues/84774", WEB, path_join, "trim", "keep-empty"
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.out.write_text(canonical(result) + "\n")
    print({k: result[k]["durable"] for k in ("retrieval", "tool")})
