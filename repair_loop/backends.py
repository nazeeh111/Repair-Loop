"""Two additional replay applications. Inputs are data, with no file or URL access."""

from __future__ import annotations

import contextlib
import io
import json
import re
import sqlite3
import zipfile
from difflib import SequenceMatcher

from .application import EXPAND, FOCUS, KEY, tokens, transform
from .core import Refusal, require


def query(data, config):
    if config["prompt"] == FOCUS:
        return data["entity"]
    return data["query"] + (" " + data.get("synonyms", "") if config["prompt"] == EXPAND else "")


def search_db(data, config, cache):
    """A support desk backed by SQLite FTS5 with a paged relational ticket store."""
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE tickets(page INTEGER, id TEXT PRIMARY KEY, status TEXT)")
        db.executemany(
            "INSERT INTO tickets VALUES(?,?,?)",
            [(i, k, v) for i, t in enumerate(data["pages"], 1) for k, v in t.items()],
        )
        docs = data["documents"]
        if cache is None:
            try:
                db.execute(
                    "CREATE VIRTUAL TABLE kb USING fts5(body,tokenize='unicode61 remove_diacritics 0')"
                )
            except sqlite3.OperationalError:
                raise Refusal("SQLite FTS5 required") from None
            mode = config["retrieval.tokens"]

            def norm(s):
                return " ".join(sorted(tokens(s, mode)))

            db.executemany(
                "INSERT INTO kb(rowid,body) VALUES(?,?)",
                [(i + 1, norm(d["title"])) for i, d in enumerate(docs)],
            )
            # Only quoted word terms, never raw user FTS expressions.
            words = re.findall(r"[^\W_]+", norm(query(data, config)))[:32]
            expr = " OR ".join('"' + w + '"' for w in words)
            scores = [0.0] * len(docs)
            for idx, bm in (
                db.execute("SELECT rowid,bm25(kb) FROM kb WHERE kb MATCH ?", (expr,))
                if expr
                else ()
            ):
                n = idx - 1
                if config["retrieval.rank"] == "exact":
                    scores[n] = float(norm(docs[n]["title"]) == norm(query(data, config))) - bm
                elif config["retrieval.rank"] == "idf":
                    scores[n] = -bm
                else:
                    scores[n] = len(
                        set(words) & set(re.findall(r"[^\W_]+", norm(docs[n]["title"])))
                    )
            order = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i])
        else:
            order, scores = cache["ranking"], cache["scores"]
        chosen = order[: config["retrieval.depth"]]
        answer = None
        calls = []
        for idx in chosen:
            field = "key" if config["skill"] == KEY else "ref"
            key = transform(docs[idx][field], config["code.argument"])
            for page in range(1, 1 + min(config["tool.pages"], len(data["pages"]))):
                record = db.execute(
                    "SELECT status FROM tickets WHERE id=? AND page=?", (key, page)
                ).fetchone()
                calls.append(
                    {"document": idx, "page": page, "argument": key, "hit": record is not None}
                )
                if record:
                    answer = record[0]
                    break
            if answer is not None:
                break
        return {
            "output": answer,
            "trace": {"ranking": order, "scores": scores, "retrieved": chosen, "calls": calls},
        }


def archive(data, config, cache):
    """A collection finder with character alignment and numbered metadata volumes."""
    docs = data["documents"]
    if cache is None:

        def clean(s):
            mode = config["retrieval.tokens"]
            if mode == "space":
                return s.casefold()
            return " ".join(sorted(tokens(s, mode)))

        q = clean(query(data, config))

        def measure(doc):
            title = clean(doc["title"])
            ratio = SequenceMatcher(None, q, title, autojunk=False).ratio()
            if config["retrieval.rank"] == "exact":
                ratio = 1.0 if title == q else 0.0
            if config["retrieval.rank"] == "idf":
                ratio = 0.5 * ratio + 0.5 * len(set(q.split()) & set(title.split())) / max(
                    1, len(q.split())
                )
            return round(ratio, 6)

        scores = [measure(d) for d in docs]
        order = sorted((i for i, s in enumerate(scores) if s >= 0.68), key=lambda i: -scores[i])
    else:
        order, scores = cache["ranking"], cache["scores"]
    chosen = order[: config["retrieval.depth"]]
    calls = []
    answer = None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, page in enumerate(data["pages"], 1):
            z.writestr(str(i) + ".json", json.dumps(page))
    with zipfile.ZipFile(buf) as z:
        for idx in chosen:
            key = transform(
                docs[idx]["key" if config["skill"] == KEY else "ref"], config["code.argument"]
            )
            for i in range(1, 1 + min(len(data["pages"]), config["tool.pages"])):
                found = json.loads(z.read(str(i) + ".json")).get(key)
                calls.append(
                    {"document": idx, "argument": key, "page": i, "hit": found is not None}
                )
                if found is not None:
                    answer = found
                    break
            if answer is not None:
                break
    return {
        "output": answer,
        "trace": {"ranking": order, "scores": scores, "retrieved": chosen, "calls": calls},
    }


def run(data, config, cache):
    require(data["backend"] in ("tickets", "archive"))
    return (search_db if data["backend"] == "tickets" else archive)(data, config, cache)
