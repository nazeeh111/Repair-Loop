import unittest
from copy import deepcopy
from pathlib import Path

from repair_loop.core import Refusal, digest, read
from research import audit, bench, model
from research.cases import cases

ROOT = Path(__file__).resolve().parents[1]


class Study(unittest.TestCase):
    def test_corrupted_or_incomplete_trials_fail(self):
        directory = ROOT / "evidence" / "primary"
        case = next(cases("development"))
        row = bench.evaluate(case, [], "agent", 6)
        audit.verify_row(case, row)
        for k in ("binding", "cost", "durable", "checks", "claim"):
            broken = deepcopy(row)
            broken[k] = {"extra": 1} if k == "cost" else "tampered"
            with self.assertRaises(Refusal):
                audit.verify_row(case, broken)
        with self.assertRaisesRegex(Refusal, "incomplete"):
            audit.verify_set({case["id"]: case}, [row], "primary", [], False)
        with self.assertRaisesRegex(Refusal, "duplicate"):
            audit.verify_set({case["id"]: case}, [row, row], "primary", [], False)
        if directory.exists():
            self.assertEqual(read(directory / "manifest.json")["protocol"], bench.signature())

    def test_model_binding_and_accounting(self):
        case = next(cases("development"))
        pref = {
            "case": case["id"],
            "worker": model.WORKER,
            "weights": model.WEIGHT,
            "prompt_sha256": digest(model.prompt(case)),
            "prompt_tokens": 400,
            "sampled_tokens": 2,
            "completion": "?",
            "choice": None,
            "elapsed_s": 1.2,
            "setup_s": 0.1,
        }
        self.assertIsNone(model.checked(case, pref))
        self.assertEqual(bench.evaluate(case, [], "qwen-agent", 6, pref)["model"], pref)
        for bad in (
            None,
            {},
            pref | {"case": "wrong"},
            pref | {"prompt_sha256": "no"},
            pref | {"choice": "A"},
        ):
            with self.assertRaises(Refusal):
                bench.evaluate(case, [], "qwen-agent", 6, bad)
