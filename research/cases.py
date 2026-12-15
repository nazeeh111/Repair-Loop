"""A small paired panel. The policy never imports case labels or test answers.

Source adapters exercise distinct query and data formats. All ultimately run the
same reviewed lookup engine. Chronology is constructed, not a production log.
"""

from __future__ import annotations

import csv
import io
import json
import random
import sqlite3
from xml.etree import ElementTree

from repair_loop.application import DEFAULT, execute
from repair_loop.checks import OBJECTIVE, validate_suite
from repair_loop.core import digest, require

# Domain, source adapter, search suffix, response unit, record prefix.
DEVELOPMENT = (
    ("harbor", "json", "water taxi", "berth", "H"),
    ("library", "json", "reading room", "shelf", "B"),
    ("parcel", "lines", "collection center", "locker", "P"),
    ("museum", "lines", "guided tour", "gallery", "M"),
)
UNSEEN = (
    ("transit", "csv", "evening departure", "platform", "T"),
    ("campus", "csv", "tutorial group", "hall", "C"),
    ("inventory", "sql", "spare part", "bin", "I"),
    ("support", "sql", "repair request", "queue", "S"),
    ("auditorium", "xml", "concert ticket", "gate", "A"),
    ("sports", "xml", "final match", "court", "F"),
)
FAULTS = {
    "truncate": "retrieval.depth",
    "tie": "retrieval.rank",
    "split": "retrieval.tokens",
    "accent": "retrieval.tokens",
    "expand": "prompt",
    "focus": "prompt",
    "escaped": "code.argument",
    "case": "code.argument",
    "padding": "code.argument",
    "numeric": "code.argument",
    "mapping": "skill",
    "pagination": "tool.pages",
    "two-stage": None,
    "two-routes": None,
}
NOUNS = (
    "Birch",
    "Cedar",
    "Dove",
    "Elm",
    "Fern",
    "Grove",
    "Holly",
    "Iris",
    "Jasper",
    "Kite",
    "Lotus",
    "Moon",
    "Nile",
    "Orchid",
    "Pine",
    "Quartz",
    "Ridge",
    "Spruce",
    "Tulip",
    "Vale",
)


def connector(kind, docs, records):
    """Round-trip through real parsers and a temporary, read-only-to-the-policy index."""
    keys = ("title", "key", "ref")
    if kind == "json":
        return json.loads(json.dumps([docs, records]))
    if kind == "lines":
        rows = "\n".join(json.dumps(d) for d in docs)
        docs = [json.loads(row) for row in rows.splitlines()]
        records = [dict(json.loads(json.dumps(list(page.items())))) for page in records]
    elif kind == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=keys)
        writer.writeheader()
        writer.writerows(docs)
        docs = list(csv.DictReader(io.StringIO(buf.getvalue())))
        pages = []
        for record in records:
            buf = io.StringIO()
            csv.writer(buf).writerows(record.items())
            pages.append(dict(csv.reader(io.StringIO(buf.getvalue()))))
        records = pages
    elif kind == "sql":
        db = sqlite3.connect(":memory:")
        try:
            db.execute("CREATE TABLE items(title, key, ref)")
            db.executemany("INSERT INTO items VALUES(:title,:key,:ref)", docs)
            docs = [
                dict(zip(keys, row)) for row in db.execute("SELECT * FROM items ORDER BY rowid")
            ]
            db.execute("CREATE TABLE slots(page, key, answer)")
            db.executemany(
                "INSERT INTO slots VALUES(?,?,?)",
                [(i, k, v) for i, page in enumerate(records) for k, v in page.items()],
            )
            records = [
                dict(db.execute("SELECT key,answer FROM slots WHERE page=?", (i,)))
                for i in range(len(records))
            ]
        finally:
            db.close()
    elif kind == "xml":
        tree = ElementTree.Element("feed")
        for doc in docs:
            ElementTree.SubElement(tree, "entry", doc)
        for page in records:
            node = ElementTree.SubElement(tree, "page")
            for k, v in page.items():
                ElementTree.SubElement(node, "row", key=k, answer=v)
        root = ElementTree.fromstring(ElementTree.tostring(tree))
        docs = [dict(node.attrib) for node in root.findall("entry")]
        records = [
            {item.get("key"): item.get("answer") for item in page} for page in root.findall("page")
        ]
    else:
        raise ValueError("unknown connector")
    return docs, records


def row(app, fault, day, index):
    domain, kind, suffix, unit, prefix = app
    seed = int(digest((domain, fault, day, index))[:12], 16)
    rng = random.Random(seed)
    code = str(1000 + seed % 8999)
    entity = rng.choice(NOUNS) + code
    key = prefix + "/" + code
    answer = f"{unit} {rng.randrange(10, 98)}"
    token = key
    ref = "ref-" + code
    title = f"{entity} {suffix}"
    query = title
    synonyms = "listing"
    distractors = []
    page_index = 0
    protected = index in (4, 5, 6)
    changed = index in (2, 3, 7, 8)
    # Some incident-only fixes fail on different depths or on literal protected IDs.
    variant = int(digest((domain, day, fault))[:4], 16)

    def stub(i):
        return {"title": query + " old" * i, "key": f"OLD%2F{i}", "ref": f"old-{i}"}

    if protected:
        if (
            index == 5
            and variant % 5 == 0
            and fault in ("escaped", "case", "numeric", "padding", "mapping")
        ):
            token = key = {
                "escaped": prefix + "%2F" + code,
                "case": key.lower(),
                "numeric": "00" + code,
                "padding": " " + key,
                "mapping": key,
            }[fault]
        else:
            ref = key
        query += " confirmed" if index == 4 else " details"
    elif fault in ("truncate", "two-stage"):
        count = 1 + int((variant % 3 == 0 and changed) or variant % 3 == 1)
        if index >= 7 and variant % 2 == 0:
            count = 4
        distractors = [stub(i) for i in range(count)]
        if fault == "two-stage":
            token = key.replace("/", "%2F")
    elif fault == "tie":
        distractors = [stub(3)]
    elif fault == "split":
        query = "-".join(query.split())
        entity = "catalog" + code
    elif fault == "accent":
        query = "café" + code
        title = "cafe" + code
        entity = "outlet" + code
    elif fault == "expand":
        query = "alias" + code
        entity = "series" + code
        synonyms = title
    elif fault == "focus":
        title = entity
        distractors = [{"title": suffix, "key": "OLD%2F0", "ref": "old-0"}]
    elif fault in ("escaped", "two-routes"):
        token = key.replace("/", "%2F")
        if fault == "two-routes":
            ref = key if not changed or variant % 2 else "legacy"
            if changed and variant % 2:
                token = "key:" + code
    elif fault == "case":
        token = key.lower()
    elif fault == "padding":
        token = key + " " if index % 2 else " " + key
    elif fault == "numeric":
        key = code
        token = "00" + code
    elif fault == "mapping":
        ref, token = key, "title-" + code
    elif fault == "pagination":
        page_index = 1 + int((changed and variant % 3 == 0) or variant % 3 == 1)
        if index >= 7 and variant % 2 == 0:
            page_index = 3
    else:
        raise ValueError("unknown failure")
    docs = distractors + [{"title": title, "key": token, "ref": ref}]
    if kind in ("csv", "xml") or rng.randrange(2):
        docs.append({"title": suffix, "key": "ALT", "ref": "alt"})
    docs.append({"title": "journal archives", "key": "ARCHIVE", "ref": "sub"})
    pages = [
        {"NO" + str(i): "unrelated"}
        for i in range(max(page_index + 1, 2 if kind in ("lines", "sql") else 1))
    ]
    pages[page_index][key] = answer
    if not protected and fault in ("tie", "focus"):
        pages[0]["OLD%2F3" if fault == "tie" else "OLD%2F0"] = "superseded"
    docs, pages = connector(kind, docs, pages)
    return {
        "input": {
            "query": query,
            "entity": entity,
            "synonyms": synonyms,
            "documents": docs,
            "pages": pages,
        },
        "expected": answer,
    }


def cases(split):
    require(split in ("development", "later", "unseen"))
    apps = UNSEEN if split == "unseen" else DEVELOPMENT
    day = {"development": 1, "later": 31, "unseen": 32}[split]
    for app in apps:
        for j, fault in enumerate(FAULTS):
            rows = [row(app, fault, day, i) for i in range(9)]
            suite = {
                "app": app[0],
                "objective": OBJECTIVE,
                "dataset": f"d{day}-{j}",
                "feedback": "A lookup returned no usable answer.",
                "incident": rows[:1],
                "fresh": rows[2:4],
                "protected": rows[4:7],
                "later": rows[7:],
            }
            validate_suite(suite)
            require(len({digest(r["input"]) for r in rows}) == 9, "duplicate request")
            for i, r in enumerate(rows):
                original = execute(r["input"], DEFAULT)["output"]
                require((original == r["expected"]) == (i in (4, 5, 6)), "invalid fixture")
            yield {
                "id": f"{split}-{app[0]}-{j:02d}",
                "app": app[0],
                "source": app[1],
                "split": split,
                "family": "retrieval" if j < 6 else "tool" if j < 12 else "mixed",
                "fault": fault,
                "cause": FAULTS[fault],
                "suite": suite,
                "visible": rows[1],
            }
