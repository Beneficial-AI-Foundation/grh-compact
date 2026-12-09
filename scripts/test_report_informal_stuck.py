"""Checks for the advisory stuck-proof report."""

import json
import tempfile
import unittest
from pathlib import Path

from scripts.report_informal_stuck import summarize_failure


class StuckReportTest(unittest.TestCase):
    def test_prefers_reviewed_draft_over_later_invalid_draft(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.json"
            path.write_text(json.dumps({"proof_attempts": [
                {"number": 1, "status": "full_proof_review_failed",
                 "full_proof": "reviewed.tex", "unresolved_obligations": ["proof missing: step A"],
                 "repair_suggestions": ["prove step A"]},
                {"number": 2, "status": "invalid_full_proof", "issue": "LaTeX failed",
                 "full_proof": "invalid.tex"}]}), encoding="utf-8")
            result = summarize_failure(path)
            self.assertEqual(result["best_attempt"], 1)
            self.assertEqual(result["best_draft"], "reviewed.tex")
            self.assertEqual(result["problems"], ["proof missing: step A"])

    def test_distinguishes_evidence_gap_from_mathematical_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.json"
            path.write_text(json.dumps({"proof_attempts": [
                {"number": 1, "status": "full_proof_review_failed",
                 "unresolved_obligations": ["display evidence insufficient: missing output"]}]}),
                encoding="utf-8")
            self.assertEqual(summarize_failure(path)["category"], "evidence_gap")


if __name__ == "__main__":
    unittest.main()
