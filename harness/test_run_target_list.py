"""Check sequential target-list runs and resumable batch records."""

import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from harness import run_target_list as batch


class TargetListTest(unittest.TestCase):
    def test_resume_can_skip_reviewed_externally_without_marking_run_passed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Target.lean").write_text(
                "theorem first : True := trivial\nlemma second : True := trivial\n",
                encoding="utf-8")
            manifest = root / "targets.json"
            manifest.write_text(json.dumps({"targets": [
                {"source": "Target.lean", "target": "first"},
                {"source": "Target.lean", "target": "second"}]}))
            called = []

            def run(item, args, _log):
                called.append((item["target"], args.max_rounds))
                return "proof_budget_exhausted", None

            with patch.object(batch, "ROOT", root), patch.object(batch, "run_one", run):
                record_path = batch.main(["--targets-file", str(manifest), "--max-rounds", "1"])
                called.clear()
                batch.main(["--targets-file", str(manifest), "--resume-batch",
                            str(record_path), "--max-rounds", "4", "--proof-only",
                            "--skip-target", "first"])
            record = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertEqual(called, [("second", 4)])
            self.assertEqual(record["items"][0]["status"], "skipped")
            self.assertNotEqual(record["items"][0].get("full_proof_status"), "review_passed")
            self.assertEqual(record["status"], "partial")

    def test_runner_reads_each_theorem_status_from_its_run_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_dir = root / "harness/runs/first"
            run_dir.mkdir(parents=True)
            (run_dir / "run.json").write_text(
                json.dumps({"status": "local_informal_passed"}), encoding="utf-8")

            class Process:
                stdout = iter([f"Run: {run_dir}\n", "Status: local_informal_passed\n"])

                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

                def wait(self):
                    return 0

            args = Namespace(max_rounds=3, max_depth=4, max_gap_expansions=4,
                             max_compression_rounds=2, proof_only=False,
                             model=None, overall_model=None)
            with (patch.object(batch, "ROOT", root),
                  patch.object(batch.subprocess, "Popen", return_value=Process()) as popen):
                status, run = batch.run_one({"source": "Target.lean", "target": "first"},
                                            args, root / "target.log")
            self.assertEqual(status, "local_informal_passed")
            self.assertEqual(run, "harness/runs/first/run.json")
            command = popen.call_args.args[0]
            self.assertEqual(command[command.index("--target") + 1], "first")
            self.assertEqual(command[command.index("--max-compression-rounds") + 1], "2")

    def test_batch_continues_after_unfinished_target_and_resumes_only_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Target.lean"
            source.write_text("theorem first : True := trivial\n"
                              "lemma second : True := trivial\n", encoding="utf-8")
            manifest = root / "targets.json"
            manifest.write_text(json.dumps({"targets": [
                {"source": "Target.lean", "target": "first"},
                {"source": "Target.lean", "target": "second", "declaration_line": 2}]}),
                encoding="utf-8")
            calls = []

            def first_run(item, _args, _log):
                calls.append(item["target"])
                return ("proof_budget_exhausted" if item["target"] == "first"
                        else "local_informal_passed"), None

            with patch.object(batch, "ROOT", root), patch.object(batch, "run_one", first_run):
                record_path = batch.main(["--targets-file", str(manifest)])
            record = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertEqual(calls, ["first", "second"])
            self.assertEqual(record["status"], "partial")
            self.assertEqual([item["status"] for item in record["items"]],
                             ["proof_budget_exhausted", "local_informal_passed"])

            resumed = []

            def second_run(item, _args, _log):
                resumed.append(item["target"])
                return "local_informal_passed", None

            with patch.object(batch, "ROOT", root), patch.object(batch, "run_one", second_run):
                batch.main(["--targets-file", str(manifest),
                            "--resume-batch", str(record_path)])
            record = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertEqual(resumed, ["first"])
            self.assertEqual(record["status"], "complete")

    def test_duplicate_target_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Target.lean").write_text("theorem foo : True := trivial\n",
                                               encoding="utf-8")
            manifest = root / "targets.json"
            manifest.write_text(json.dumps({"targets": [
                {"source": "Target.lean", "target": "foo"},
                {"source": "Target.lean", "target": "foo"}]}), encoding="utf-8")
            with patch.object(batch, "ROOT", root), self.assertRaisesRegex(ValueError, "duplicate"):
                batch.load_targets(manifest)


if __name__ == "__main__":
    unittest.main()
