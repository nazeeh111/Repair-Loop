import unittest

from repair_loop.core import Refusal
from research.cost_limits import build, limit


class WorkLimits(unittest.TestCase):
    def test_exhausted_attempts_still_cost_work(self):
        sample = [(7, False), (50, True), (56, True), (60, False)]
        empty = limit(sample, 0)
        self.assertIsNone(empty["work_per_durable"])
        self.assertEqual(empty["exhausted"], 4)
        self.assertEqual(limit(sample, 49)["durable"], 0)
        at = limit(sample, 50)
        self.assertEqual(at["durable"], 1)
        self.assertEqual(at["work_per_durable"], 157)
        self.assertEqual(at["completed_without_repair"], 1)
        self.assertEqual(at["exhausted"], 2)
        self.assertEqual(at["failed_work"], 107)
        full = limit(sample, 60)
        self.assertEqual(full["durable"], 2)
        self.assertEqual(full["work"], 173)
        self.assertEqual(full["failed_work"], 67)
        self.assertEqual(full["exhausted"], 0)
        for invalid in (-1, 4.5, True):
            with self.assertRaises(Refusal):
                limit(sample, invalid)

    def test_identical_ceiling_grid_and_partitions(self):
        cases = {"a": {"family": "retrieval"}, "b": {"family": "tool"}}
        trials = [
            {
                "id": key,
                "budget": 6,
                "method": policy,
                "cost": {"requests": 1, "rankings": 1, "lookups": calls},
                "durable": key == "a",
            }
            for policy, calls in (("x", 0), ("y", 1))
            for key in cases
        ]
        rows = build(cases, trials)
        self.assertEqual(len(rows), 2 * 3 * 4)
        for policy in ("x", "y"):
            grid = [r for r in rows if r["method"] == policy and r["group"] == "all"]
            self.assertEqual([r["limit"] for r in grid], [0, 1, 2, 3])
            self.assertEqual([r["n"] for r in grid], [2] * 4)
            self.assertEqual(grid[-1]["durable"], 1)
            self.assertEqual(grid[-1]["exhausted"], 0)
            self.assertEqual(grid[-2]["durable"], int(policy == "x"))
