"""One private SQLite journal per application, local pointer and effect outbox."""

from __future__ import annotations

import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .application import CHOICES, apply, configuration
from .core import (
    STAGES,
    canonical,
    digest,
    fields,
    fingerprint,
    integer,
    loads,
    name,
    read,
    require,
)


def validate_grant(grant):
    fields(grant, ("app", "environment", "edit", "promote", "rollback", "budget"))
    name(grant["app"])
    require(grant["environment"] in STAGES, "unknown environment")
    keys = grant["edit"]
    require(
        type(keys) is list
        and all(type(k) is str for k in keys)
        and len(keys) == len(set(keys)) >= 1
        and set(keys) <= CHOICES.keys(),
        "unknown edit right",
    )
    for key in ("promote", "rollback"):
        require(type(grant[key]) is bool, "invalid grant")
    require(not grant["promote"] or grant["rollback"], "a release requires a rollback grant")
    require(
        not grant["promote"] or grant["environment"] == "replay",
        "this backend can only release to the local replay pointer",
    )
    integer(grant["budget"], 1, 32)
    return grant


class Ledger:
    """Treat the project owner and this database as trusted, external replies as data."""

    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / "history.sqlite3"
        self.policy = self.root / "grant.json"
        require(self.path.is_file() and self.policy.is_file(), "initialize this workspace first")

    @classmethod
    def create(cls, root, config, grant, bank=None):
        validate_grant(grant)
        configuration(config)
        if bank is not None:
            from .knowledge import validate

            validate(bank)
        root = Path(root)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(not root.is_symlink() and not any(root.iterdir()), "workspace must be new or empty")
        os.chmod(root, 0o700)
        with (root / "grant.json").open("x") as f:
            f.write(canonical(grant) + "\n")
        if bank is not None:
            with (root / "knowledge.json").open("x") as f:
                f.write(canonical(bank) + "\n")
        path = root / "history.sqlite3"
        path.touch(mode=0o600, exist_ok=False)
        obj = cls(root)
        with obj.transaction() as db:
            db.execute(
                "CREATE TABLE history(seq INTEGER PRIMARY KEY, body TEXT NOT NULL, hash TEXT UNIQUE NOT NULL)"
            )
            db.execute("CREATE TABLE experiments(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE trials(run TEXT, step TEXT, body TEXT NOT NULL, hash TEXT, PRIMARY KEY(run,step))"
            )
            db.execute(
                "CREATE TABLE effects(id TEXT PRIMARY KEY, state TEXT NOT NULL, body TEXT NOT NULL)"
            )
            obj._append(db, None, config, "initialize", secrets.token_hex(16), grant)
        return obj

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(
            self.path.as_uri() + "?mode=rw"
            if self.path.is_absolute()
            else self.path.resolve().as_uri() + "?mode=rw",
            uri=True,
            timeout=10,
        )
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def grant(self):
        return validate_grant(read(self.policy))

    @staticmethod
    def _append(db, prev, config, kind, reference, grant):
        record = {
            "seq": prev["seq"] + 1 if prev else 0,
            "previous": prev["hash"] if prev else None,
            "release": digest(config),
            "config": config,
            "kind": kind,
            "ref": reference,
            "time_ns": time.time_ns(),
            "app": grant["app"],
            "environment": grant["environment"],
            "grant": digest(grant),
        }
        h = digest(record)
        db.execute("INSERT INTO history VALUES(?,?,?)", (record["seq"], canonical(record), h))
        return record | {"hash": h}

    @staticmethod
    def _history(db):
        records = []
        for seq, raw, h in db.execute("SELECT seq,body,hash FROM history ORDER BY seq"):
            row = loads(raw)
            require(
                row["seq"] == seq == len(records)
                and digest(row) == h
                and row["previous"] == (records[-1]["hash"] if records else None)
                and digest(configuration(row["config"])) == row["release"],
                "release history diverged",
            )
            records.append(row | {"hash": h})
        require(records, "missing initial release")
        return records

    def history(self):
        with self.transaction() as db:
            return self._history(db)

    def snapshot(self):
        head, grant = self.history()[-1], self.grant()
        require(
            head["app"] == grant["app"] and head["environment"] == grant["environment"],
            "workspace cannot change application or environment",
        )
        return head, grant

    def trial(self, run, step, compute):
        """Commit a complete, deterministic pure test before moving to the next one."""
        with self.transaction() as db:
            hit = db.execute(
                "SELECT body,hash FROM trials WHERE run=? AND step=?", (run, step)
            ).fetchone()
            if hit:
                result = loads(hit[0])
                require(hit[1] == digest([run, step, result]), "invalid checkpoint")
                return result
        result = compute()
        with self.transaction() as db:
            values = run, step, canonical(result), digest([run, step, result])
            db.execute("INSERT OR IGNORE INTO trials VALUES(?,?,?,?)", values)
            hit = db.execute(
                "SELECT body,hash FROM trials WHERE run=? AND step=?", (run, step)
            ).fetchone()
            require(hit == values[2:], "concurrent checks disagreed")
        return result

    @staticmethod
    def exposure_table(db):
        db.execute("CREATE TABLE IF NOT EXISTS public_inputs(request TEXT PRIMARY KEY)")

    def expose(self, requests):
        with self.transaction() as db:
            self.exposure_table(db)
            db.executemany(
                "INSERT OR IGNORE INTO public_inputs VALUES(?)",
                [(fingerprint(r),) for r in requests],
            )

    @staticmethod
    def assert_fresh(db, requests):
        Ledger.exposure_table(db)
        for request in requests:
            require(
                not db.execute(
                    "SELECT 1 FROM public_inputs WHERE request=?", (request,)
                ).fetchone(),
                "proposal input cannot count as fresh",
            )

    def lock_verification(self, head, candidate, fresh):
        """A fresh or later request cannot be shopped across candidates in this journal."""
        with self.transaction() as db:
            require(self._history(db)[-1]["hash"] == head, "stale evidence")
            db.execute(
                "CREATE TABLE IF NOT EXISTS held(request TEXT PRIMARY KEY, candidate TEXT NOT NULL)"
            )
            self.assert_fresh(db, fresh)
            for request in fresh:
                db.execute(
                    "INSERT OR IGNORE INTO held VALUES(?,?)",
                    (fingerprint(request), fingerprint(candidate)),
                )
                locked = db.execute(
                    "SELECT candidate FROM held WHERE request=?", (request,)
                ).fetchone()
                require(
                    locked == (candidate,), "fresh request was already tested on another candidate"
                )

    def save(self, report):
        key = digest(report)
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO experiments VALUES(?,?)", (key, canonical(report)))
        return report | {"id": key}

    @staticmethod
    def _report(db, key):
        row = db.execute("SELECT body FROM experiments WHERE id=?", (fingerprint(key),)).fetchone()
        require(row, "unknown experiment")
        report = loads(row[0])
        require(digest(report) == key, "experiment diverged")
        return report

    def report(self, key):
        with self.transaction() as db:
            return self._report(db, key) | {"id": key}

    def promote(self, key, context):
        with self.transaction() as db:
            report = self._report(db, key)
            head = self._history(db)[-1]
            if head["kind"] == "promote" and head["ref"] == key:
                return head
            grant = self.grant()
            require(grant["promote"] and grant["environment"] == "replay", "release outside grant")
            require(
                grant["app"] == head["app"]
                and head["environment"] == grant["environment"]
                and context == report["context"]
                and context["grant"] == digest(grant)
                and context["head"] == head["hash"],
                "stale evidence",
            )
            require(
                report["verdict"] == "verified" and report["diagnosis"]["status"] == "separated",
                "evidence insufficient",
            )
            self.assert_fresh(db, report["held"])
            config = apply(head["config"], report["diagnosis"]["patch"], grant["edit"])
            from .knowledge import key as prior_key

            require(context.get("prior") == prior_key(self), "prior evidence changed")
            require(report["candidate"] == digest(config), "candidate changed")
            return self._append(db, head, config, "promote", key, grant)

    @staticmethod
    def lineage(history):
        """Reconstruct the active chain. A rollback consumes only its current tip."""
        lineage = []
        for row in history:
            if row["kind"] == "rollback":
                require(len(lineage) > 1, "invalid rollback history")
                lineage.pop()
                require(lineage[-1]["release"] == row["release"], "rollback target mismatch")
            else:
                lineage.append(row)
        return lineage

    def rollback(self, expected_head):
        with self.transaction() as db:
            history = self._history(db)
            head = history[-1]
            if head["kind"] == "rollback" and head["ref"] == expected_head:
                return head
            grant = self.grant()
            require(
                grant["rollback"]
                and grant["app"] == head["app"]
                and grant["environment"] == head["environment"] == "replay",
                "rollback outside grant",
            )
            require(
                expected_head == head["hash"] and len(self.lineage(history)) > 1,
                "no matching release to undo",
            )
            return self._append(
                db, head, self.lineage(history)[-2]["config"], "rollback", expected_head, grant
            )

    def reserve(self, effect):
        """Write intent before I/O. Any unresolved row blocks blind redelivery."""
        key = digest(effect)
        with self.transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO effects VALUES(?, 'uncertain', ?)", (key, canonical(effect))
            )
            created = db.execute("SELECT changes()").fetchone()[0] == 1
        return key, created

    def effect(self, key):
        with self.transaction() as db:
            row = db.execute(
                "SELECT state,body FROM effects WHERE id=?", (fingerprint(key),)
            ).fetchone()
            require(row and digest(loads(row[1])) == key, "unknown effect")
            return {"id": key, "state": row[0], "intent": loads(row[1])}

    def confirm(self, key, received):
        require(received == self.effect(key)["intent"], "effect mismatch")
        with self.transaction() as db:
            db.execute("UPDATE effects SET state='confirmed' WHERE id=?", (key,))
        return self.effect(key)
