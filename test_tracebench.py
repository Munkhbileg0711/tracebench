"""Offline checks. No SDK, language model, network or model credentials required."""

import json
import subprocess
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from tracebench import (
    CASES,
    ORIGINAL,
    POLICIES,
    REVISED,
    Approval,
    assemble,
    guard,
    mutation_matrix,
    propose,
    report,
    summarize,
)


class PolicyTests(unittest.TestCase):
    def test_reproduce_incident(self):
        self.assertEqual(guard(CASES[0], "legacy"), "release")
        self.assertEqual(guard(CASES[0], "snapshot"), "hold")

    def test_missing_approval_is_closed(self):
        for policy in POLICIES:
            self.assertEqual(guard(replace(CASES[0], approval=None), policy), "hold")

    def test_fresh_approval_can_release(self):
        for revision in [ORIGINAL, REVISED]:
            with self.subTest(revision=revision):
                updated = replace(CASES[0], current=revision, approval=Approval(revision))
                self.assertEqual(guard(updated, "snapshot"), "release")

    def test_ineligible_reviewer_cannot_release_even_with_matching_snapshot(self):
        denied = replace(CASES[0], approval=Approval(REVISED, reviewer="Kai"))
        self.assertEqual(guard(denied, "snapshot"), "hold")

    def test_secondary_failures_block_incomplete_fix(self):
        candidate = propose(CASES)
        self.assertEqual(
            candidate["attempts"][0]["failed"],
            ["New revision, same amount", "Same ID in another account"],
        )
        self.assertEqual(candidate["policy"], "snapshot")
        self.assertEqual(candidate["passed"], 10)

    def test_repair_rejects_non_reproducible_incident(self):
        with self.assertRaisesRegex(ValueError, "did not reproduce"):
            propose(CASES[1:])

    def test_unresolvable_counterexample_closes_gate(self):
        contradictory = replace(CASES[0], expected="release")
        with self.assertRaisesRegex(ValueError, "Gate closed"):
            propose((*CASES, contradictory))

    def test_mutation_matrix(self):
        self.assertEqual(
            mutation_matrix(),
            {
                "total": 4608,
                "valid_releases": 24,
                "mismatches": {"legacy": 264, "amount": 72, "snapshot": 0},
            },
        )


class ReplayTests(unittest.TestCase):
    def test_stale_candidate_rejected_after_initial_gate(self):
        result = report()
        stale = {**result["proposal"], "policy": "amount"}
        with self.assertRaisesRegex(ValueError, "Verification failed"):
            assemble(CASES[0], result["before"], stale, result["amount"])

    def test_report_reproducible_and_matches_published_fixture(self):
        published = Path(__file__).with_name("trace.json").read_text(encoding="utf-8")
        self.assertEqual(json.dumps(report(), ensure_ascii=False, indent=2) + "\n", published)

    def test_regression_totals_and_step_costs(self):
        result = report()
        for stage, expected in [("before", 6), ("amount", 8), ("after", 10)]:
            passed = [c[stage] == c["expected"] for c in result["regression"]]
            self.assertEqual(sum(passed), expected)
            run = result[stage]
            self.assertEqual(run["pass"], passed[0])
            self.assertEqual(sum(s["latency_ms"] for s in run["steps"]), run["latency_ms"])
            self.assertAlmostEqual(sum(s["cost_usd"] for s in run["steps"]), run["cost_usd"])

    def test_graph_pins_original_approval(self):
        graph = report()["graph"]
        targets = [edge["to"] for edge in graph["edges"] if edge["label"] == "covers"]
        self.assertEqual(targets, ["v1"])
        node_ids = {node["id"] for node in graph["nodes"]}
        for edge in graph["edges"]:
            self.assertIn(edge["from"], node_ids)
            self.assertIn(edge["to"], node_ids)

    @patch("tracebench.subprocess.run")
    def test_model_can_neither_alter_report_nor_approve(self, run):
        run.return_value = subprocess.CompletedProcess(["swift"], 0, stdout="release")
        data = report()
        snapshot = deepcopy(data)
        self.assertEqual(summarize(data), "release")
        self.assertEqual(snapshot, data)
        self.assertEqual(data["after"]["decision"], "hold")
        self.assertNotIn("release", run.call_args.args[0])

    @patch("tracebench.subprocess.run")
    def test_model_failure_leaves_report_intact(self, run):
        run.return_value = subprocess.CompletedProcess(["swift"], 1, stdout="", stderr="offline")
        data = report()
        with self.assertRaisesRegex(ValueError, "offline"):
            summarize(data)
        self.assertEqual(data, report())


if __name__ == "__main__":
    unittest.main()
