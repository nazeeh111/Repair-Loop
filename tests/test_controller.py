"""Interrupt the conformance test at its only live effect and check recovery."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from repair_loop.application import DEFAULT
from repair_loop.core import Refusal, read
from repair_loop.ledger import Ledger
from research import audit
from scripts import check_controller

ROOT = Path(__file__).resolve().parents[1]


class ControllerResume(unittest.TestCase):
    def test_after_promotion_before_restoration(self):
        base = ROOT / "evidence" / "primary"
        bank = read(ROOT / "evidence" / "development-bank.json")
        trial = next(
            t
            for t in audit.rows(base / "trials.jsonl.gz")
            if t["method"] == "repair" and t["budget"] == 6 and t["durable"]
        )
        case = next(c for c in audit.rows(base / "cases.jsonl.gz") if c["id"] == trial["id"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with (
                patch.object(Ledger, "rollback", side_effect=InterruptedError),
                self.assertRaises(InterruptedError),
            ):
                check_controller.run(case, trial, root, bank)
            store = Ledger(root / case["id"])
            self.assertEqual([r["kind"] for r in store.history()], ["initialize", "promote"])
            with patch.object(check_controller, "investigate", side_effect=AssertionError):
                first = check_controller.run(case, trial, root, bank)
                self.assertTrue(first["rolled_back"])
                self.assertEqual(store.history()[-1]["config"], DEFAULT)
                second = check_controller.run(case, trial, root, bank)
                self.assertEqual(first, second)
                stale = deepcopy(case)
                stale["suite"]["feedback"] += " updated"
                with self.assertRaisesRegex(Refusal, "evidence changed"):
                    check_controller.run(stale, trial, root, bank)
            self.assertEqual(
                [r["kind"] for r in store.history()], ["initialize", "promote", "rollback"]
            )
