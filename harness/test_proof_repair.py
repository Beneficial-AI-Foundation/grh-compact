"""Check focused repair requests without model calls."""

import json
import tempfile
import unittest
from pathlib import Path

from harness.proof_repair import failure_kind, repair_request


class ProofRepairTest(unittest.TestCase):
    def test_fact_audit_repair_includes_prior_bundle_and_disputed_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / "proof_01/full_proof_bundle.json"
            bundle.parent.mkdir()
            bundle.write_text('{"proof_tex":"prior argument","allowed_facts":[]}', encoding="utf-8")
            audit = root / "proof_01/fact_audit"
            audit.mkdir()
            (audit / "result.json").write_text(json.dumps({"facts": [
                {"lean_name": "Foo.bar", "claim": "P", "audit_status": "insufficient_evidence",
                 "claim_match_reason": "section variables missing", "scope_variables": "variable (x : X)"},
                {"lean_name": "Foo.ok", "claim": "Q", "audit_status": "trusted_library"}]}),
                encoding="utf-8")
            attempt = {"status": "invalid_full_proof", "issue": "Allowed facts audit failed",
                       "fact_audit": "proof_01/fact_audit",
                       "full_proof_bundle": "proof_01/full_proof_bundle.json"}
            prompt = repair_request(attempt, root)
            self.assertEqual(failure_kind(attempt), "fact_audit")
            self.assertIn("section variables missing", prompt)
            self.assertIn("previous draft", prompt)
            self.assertIn("prior argument", prompt)
            self.assertNotIn("Foo.ok", prompt)

    def test_failure_categories_do_not_conflate_review_and_format(self):
        self.assertEqual(failure_kind({"status": "full_proof_review_failed"}), "argument")
        self.assertEqual(failure_kind({"issue": "LaTeX compilation failed"}), "latex")
        self.assertEqual(failure_kind({"issue": "invalid allowed fact: Foo.bar"}),
                         "fact_manifest")

    def test_review_repair_includes_specific_suggestion(self):
        attempt = {"status": "full_proof_review_failed",
                   "unresolved_obligations": ["proof missing: justify cancellation"],
                   "repair_suggestions": ["At cancellation, establish the factor is nonzero."]}
        prompt = repair_request(attempt, Path("/tmp"))
        self.assertIn("proof missing: justify cancellation", prompt)
        self.assertIn("At cancellation, establish the factor is nonzero.", prompt)


if __name__ == "__main__":
    unittest.main()
