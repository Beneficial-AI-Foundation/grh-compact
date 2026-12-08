"""Selection checks for the automatic informal-proof frontier runner."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import advance_informal_fact_coverage as advance
from scripts.advance_informal_fact_coverage import BASE_AUDIT, ROOT, select_next
from scripts.check_informal_fact_coverage import check


class AdvanceInformalFactCoverageTest(unittest.TestCase):
    def test_next_target_uses_reviewed_fact_locations(self):
        audit = json.loads(BASE_AUDIT.read_text(encoding="utf-8"))
        coverage = check(ROOT, BASE_AUDIT, audit["roots"])
        self.assertEqual(select_next(coverage, audit),
                         ("analyticAt_entireL",
                          "src/Lib/Analytic/Landau/PolarLandau.lean", 52))

    def test_excluded_target_is_skipped(self):
        audit = json.loads(BASE_AUDIT.read_text(encoding="utf-8"))
        coverage = check(ROOT, BASE_AUDIT, audit["roots"])
        selected = select_next(coverage, audit, {"analyticAt_entireL"})
        self.assertIsNotNone(selected)
        self.assertNotEqual(selected[0], "analyticAt_entireL")

    def test_failed_runs_require_matching_source_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/Target.lean"
            source.parent.mkdir()
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            run = root / "harness/runs/target_1/run.json"
            run.parent.mkdir(parents=True)
            record = {"target": "target", "source": "src/Target.lean",
                      "source_sha256": advance.sha256(source),
                      "status": "proof_budget_exhausted"}
            run.write_text(json.dumps(record), encoding="utf-8")
            with patch.object(advance, "ROOT", root):
                self.assertEqual(advance.failed_runs({"target"}), {"target": run})
                source.write_text("theorem target : False := by sorry\n", encoding="utf-8")
                self.assertEqual(advance.failed_runs({"target"}), {})

    def test_batch_continues_after_exhausted_proof(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base_path = root / "base.json"
            base_path.write_text(json.dumps({"roots": []}), encoding="utf-8")
            incomplete = {"status": "incomplete", "missing_proofs": ["first", "second"],
                          "issues": [{"kind": "missing_reviewed_proof"}]}
            covered = {"status": "covered", "missing_proofs": [], "issues": []}
            failed_path = root / "failed/run.json"
            passed_path = root / "passed/run.json"
            first_checks = 0

            def failed(names):
                nonlocal first_checks
                if names == {"first"}:
                    first_checks += 1
                    return {"first": failed_path} if first_checks == 2 else {}
                return {}

            def passing(names):
                return {"second": passed_path} if names == {"second"} else {}

            runner = Mock(return_value=subprocess.CompletedProcess([], 0))
            with (patch.object(advance, "ROOT", root),
                  patch.object(advance, "BASE_AUDIT", base_path),
                  patch.object(advance, "COVERAGE", root / "coverage.json"),
                  patch.object(advance, "check", return_value=incomplete),
                  patch.object(advance, "reconcile", side_effect=[({}, incomplete, {}),
                                                                  ({}, covered, {})]),
                  patch.object(advance, "select_next", side_effect=[
                      ("first", "src/First.lean", 1), ("second", "src/Second.lean", 2)]),
                  patch.object(advance, "failed_runs", side_effect=failed),
                  patch.object(advance, "passing_runs", side_effect=passing),
                  patch.object(advance.subprocess, "run", runner),
                  patch.object(advance.sys, "argv", ["advance", "--max-targets", "2"])):
                self.assertEqual(advance.main(), 0)
            self.assertEqual(runner.call_count, 2)


if __name__ == "__main__":
    unittest.main()
