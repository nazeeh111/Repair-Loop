"""End-to-end checks exercise the real interpreter worker."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from repair_loop.application import DEFAULT, apply, execute
from repair_loop.checks import isolated
from repair_loop.core import Refusal, canonical, loads
from repair_loop.demo import fixtures
from repair_loop.ledger import Ledger
from repair_loop.loop import investigate, promote, proposal


class Releases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.suite, self.grant, self.trace = fixtures("tool")
        self.store = Ledger.create(self.root, DEFAULT, self.grant)

    def test_interrupted_then_released_and_rolled_back(self):
        calls = []

        def fail_once(data, cfg, **kwargs):
            calls.append(cfg)
            if len(calls) == 3:
                raise InterruptedError
            return isolated(data, cfg, **kwargs)

        with (
            patch("repair_loop.loop.isolated", side_effect=fail_once),
            self.assertRaises(InterruptedError),
        ):
            investigate(self.store, self.suite, self.trace)
        self.assertEqual(len(self.store.history()), 1)
        with patch("repair_loop.loop.isolated", wraps=isolated) as runner:
            report = investigate(self.store, self.suite, self.trace)
            self.assertEqual(runner.call_count, 13)
            self.assertEqual(investigate(self.store, self.suite, self.trace), report)
            self.assertEqual(runner.call_count, 13)
        self.assertEqual(report["verdict"], "verified")
        self.assertIn("unquote(key)", report["diff"])
        self.assertEqual(report["checks"]["fresh"]["after"]["passed"], 2)
        key = report["id"]
        self.assertEqual(report, self.store.report(key))
        for group in ("feedback", "dataset", "fresh", "protected", "later"):
            changed = deepcopy(self.suite)
            if group in ("feedback", "dataset"):
                changed[group] += "2"
            else:
                changed[group][0]["expected"] = "unavailable"
            with self.assertRaises(Refusal):
                promote(self.store, changed, self.trace, key)
        with patch("repair_loop.loop.revision", return_value="new"), self.assertRaises(Refusal):
            promote(self.store, self.suite, self.trace, key)
        self.store.policy.write_text(canonical(self.grant | {"promote": False}))
        with self.assertRaises(Refusal):
            promote(self.store, self.suite, self.trace, key)
        self.store.policy.write_text(canonical(self.grant))
        deployed = promote(self.store, self.suite, self.trace, key)
        self.assertEqual(deployed, promote(self.store, self.suite, self.trace, key))
        self.assertEqual(len(self.store.history()), 2)
        row = self.suite["fresh"][1]
        self.assertEqual(execute(row["input"], deployed["config"])["output"], row["expected"])
        with self.assertRaises(Refusal):
            self.store.rollback("wrong-head")
        restored = self.store.rollback(deployed["hash"])
        self.assertEqual(restored, self.store.rollback(deployed["hash"]))
        self.assertEqual(restored["config"], DEFAULT)
        self.assertIsNone(execute(row["input"], restored["config"])["output"])
        with self.assertRaises(Refusal):
            promote(self.store, self.suite, self.trace, key)

    def test_regression_blocks(self):
        self.suite["protected"][0]["input"]["documents"][0]["key"] = "CB%2F42"
        self.suite["protected"][0]["input"]["pages"] = [{"CB%2F42": "08:10"}]
        report = investigate(self.store, self.suite, self.trace)
        self.assertEqual(report["verdict"], "keep")
        self.assertEqual(report["checks"]["protected"]["after"]["passed"], 1)
        with self.assertRaises(Refusal):
            promote(self.store, self.suite, self.trace, report["id"])
        self.assertEqual(len(self.store.history()), 1)

    def test_data_minimization_and_binding(self):
        public = proposal(self.store, self.suite, self.trace)
        self.assertNotIn("North Pier", canonical(public))
        self.assertNotIn("08:10", canonical(public))
        with self.assertRaises(Refusal):
            investigate(
                self.store, self.suite, self.trace, reply={"binding": "stale", "order": [0]}
            )
        with self.assertRaises(Refusal):
            investigate(
                self.store,
                self.suite,
                self.trace,
                reply={"binding": public["binding"], "order": [0], "grant": True},
            )
        with self.assertRaises(Refusal):
            investigate(self.store, self.suite, self.trace | {"response": "1" * 64})
        self.suite["later"] = [self.suite["incident"][0]]
        with self.assertRaises(Refusal):
            investigate(self.store, self.suite, self.trace)

    def test_rehearsal_cannot_promote_to_other_environments(self):
        for env in ("staging", "production"):
            with self.assertRaises(Refusal):
                Ledger.create(self.root / env, DEFAULT, self.grant | {"environment": env})
        for patch_data in (
            {"objective": "pass"},
            {"retrieval.depth": True},
            {"code.argument": "unknown"},
            {"tool.pages": 2},
            {"retrieval.depth": 1},
        ):
            with self.assertRaises(Refusal):
                apply(DEFAULT, patch_data, self.grant["edit"])
        with self.assertRaises(Refusal):
            loads('{"value":1,"value":2}')

    def test_ambiguous_evidence_and_budget(self):
        self.store.policy.write_text(canonical(self.grant | {"budget": 1}))
        report = investigate(self.store, self.suite, self.trace)
        self.assertEqual(report["verdict"], "keep")
        self.assertIsNone(report["diagnosis"]["patch"])
        self.assertEqual(report["checks"], {})

    def test_uncertain_effect_is_reconciled(self):
        body = {"trace": "sample"}
        key, created = self.store.reserve(body)
        self.assertTrue(created)
        self.assertFalse(self.store.reserve(body)[1])
        with self.assertRaises(Refusal):
            self.store.confirm(key, {"trace": "different"})
        self.assertEqual(self.store.effect(key)["state"], "uncertain")
        self.assertEqual(self.store.confirm(key, body)["state"], "confirmed")
