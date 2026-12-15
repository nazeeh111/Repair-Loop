import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repair_loop import knowledge, observations, planner
from repair_loop.api import Project
from repair_loop.application import DEFAULT, execute, observe
from repair_loop.core import Refusal, canonical, digest
from repair_loop.demo import fixtures
from repair_loop.ledger import Ledger
from repair_loop.loop import investigate, promote, proposal


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.suite, self.grant, self.trace = fixtures("retrieval")
        self.store = Ledger.create(self.root / "main", DEFAULT, self.grant)

    def test_two_incidents_and_unavailable_trace(self):
        path = self.root / "trace.json"
        path.write_text(canonical(self.trace))
        project = Project(self.store, self.suite, path, True)
        first = project.dispatch("check", {})["report"]
        one = project.dispatch("promote", {"experiment": first["id"]})
        following, _, _ = fixtures("tool")
        following["app"] = self.grant["app"]
        for group in ("incident", "fresh", "later", "protected"):
            for item in following[group]:
                item["input"]["query"] += " tonight"
        project.suite = following
        trace = observe(following["incident"][0]["input"], self.store.snapshot()[0]["config"])
        path.write_text(canonical(trace))
        next_report = project.dispatch("check", {})
        self.assertTrue(next_report["release_allowed"])
        self.assertTrue(next_report["rollback_allowed"])
        second = next_report["report"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["diagnosis"]["patch"], {"code.argument": "unquote(key)"})
        two = project.dispatch("promote", {"experiment": second["id"]})
        self.assertEqual(two["release_depth"], 2)
        path.rename(path.with_suffix(".archived"))
        restore = project.dispatch("rollback", {"head": two["head"]})
        self.assertEqual(restore["active"], one["active"])
        self.assertTrue(restore["rollback_allowed"])
        self.assertEqual(
            project.dispatch("rollback", {"head": two["head"]})["head"], restore["head"]
        )
        self.assertEqual(len(self.store.history()), 4)
        reopened = Project(self.store, following, path, True)
        before = reopened.summary()["head"]
        with patch.object(reopened, "inputs", side_effect=FileNotFoundError):
            final = reopened.dispatch("rollback", {"head": before})
        self.assertFalse(final["rollback_allowed"])
        self.assertEqual(final["active"], digest(DEFAULT))
        self.assertEqual(len(self.store.history()), 5)
        self.assertEqual(reopened.dispatch("rollback", {"head": before})["head"], final["head"])

    def test_exposed_cases_never_count_as_fresh(self):
        proposal(self.store, self.suite, self.trace)
        with self.assertRaisesRegex(Refusal, "proposal input"):
            self.store.lock_verification(
                self.store.history()[0]["hash"], digest(DEFAULT), [self.trace["request"]]
            )
        fresh_mark = digest(self.suite["fresh"][0]["input"])
        self.store.lock_verification(self.store.history()[0]["hash"], digest(DEFAULT), [fresh_mark])
        with self.assertRaisesRegex(Refusal, "another candidate"):
            self.store.lock_verification(
                self.store.history()[0]["hash"], digest("other"), [fresh_mark]
            )

    def test_separate_staging_and_production(self):
        for env in ("staging", "production"):
            grant = self.grant | {"environment": env, "promote": False, "rollback": False}
            ledger = Ledger.create(self.root / env, DEFAULT, grant)
            report = observations.record(ledger, self.trace, None, "07:40")
            self.assertFalse(report["pass"])
            self.assertEqual(observations.list_records(ledger)[0]["environment"], env)
            self.assertEqual(observations.list_records(self.store), [])
            with self.assertRaises(Refusal):
                observations.record(ledger, self.trace, "changed", "07:40")
            with self.assertRaises(Refusal):
                ledger.report(report["id"])

    def test_prior_and_review_are_frozen(self):
        with patch("repair_loop.loop.isolated", side_effect=execute):
            report = investigate(self.store, self.suite, self.trace)
            advisory = knowledge.derive(self.store, [report["id"]])
            self.assertNotIn("North Pier", canonical(advisory))
            self.assertEqual({e["pass"] for e in advisory["entries"]}, {True, False})
            path = self.store.root / "knowledge.json"
            path.write_text(canonical(advisory))
            with self.assertRaisesRegex(Refusal, "stale"):
                promote(self.store, self.suite, self.trace, report["id"])
            new = investigate(self.store, self.suite, self.trace)
            self.assertEqual(new["provider"], "weighted")
            path.write_text(canonical(advisory | {"digest": "stale"}))
            with self.assertRaisesRegex(Refusal, "stale"):
                promote(self.store, self.suite, self.trace, new["id"])

    def test_known_rival_survives_provider_order(self):
        data = self.suite["incident"][0]["input"]
        data["documents"][0]["ref"] = "NP/12"
        data["documents"][0]["key"] = "NP%2F12"
        case = planner.public_case(data, execute(data, DEFAULT), "07:40", DEFAULT, DEFAULT)
        candidates = [{"code.argument": "unquote(key)"}, {"tool.pages": 2}, {"skill": planner.REF}]

        def score(p):
            return {"pass": execute(data, DEFAULT | p)["output"] == "07:40"}

        for rank in (candidates, candidates[::-1]):
            self.assertEqual(
                planner.diagnose(case, score, 3, lambda _, r=rank: r)["status"], "ambiguous"
            )
        partial = planner.diagnose(case, score, 2, lambda _: candidates[:2])
        self.assertEqual(partial["status"], "insufficient")
