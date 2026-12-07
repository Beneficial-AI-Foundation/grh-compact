"""Regression checks for the saved informal-proof dependency inventory."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.check_informal_fact_coverage import DEFAULT_AUDIT, ROOT, check


class InformalFactCoverageTest(unittest.TestCase):
    def test_reviewed_zero_symmetry_branch_is_covered(self):
        result = check(ROOT, ROOT / DEFAULT_AUDIT, ["New.zeros_on_line"])
        self.assertEqual(result["status"], "covered")
        self.assertEqual(set(result["covered_proofs"]), {
            "New.zeros_on_line", "LFunction_one_sub_eq_zero",
            "exists_isPrimitive_changeLevel_eq", "prod_euler_factor_ne_zero",
        })

    def test_main_roots_report_dependency_path(self):
        audit = ROOT / DEFAULT_AUDIT
        roots = json.loads(audit.read_text(encoding="utf-8"))["roots"]
        result = check(ROOT, audit, roots)
        self.assertEqual(result["status"], "incomplete")
        self.assertIn(["riemannHypothesis", "eventually_primeError_le_rpow",
                       "isPolar_primeError", "analyticAt_entireL"],
                      [item["path"] for item in result["issues"]])

    def test_changed_record_hash_is_rejected(self):
        data = json.loads((ROOT / DEFAULT_AUDIT).read_text(encoding="utf-8"))
        data["reviewed_targets"]["New.zeros_on_line"]["run_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as directory:
            audit = Path(directory) / "audit.json"
            audit.write_text(json.dumps(data), encoding="utf-8")
            result = check(ROOT, audit, ["New.zeros_on_line"])
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["issues"][0]["kind"], "hash_mismatch")


if __name__ == "__main__":
    unittest.main()
