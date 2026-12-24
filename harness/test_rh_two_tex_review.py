"""Regression checks for manuscript integration and cross-session scheduling."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from harness import rh_two_tex_review as review


class ManuscriptReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state_file = self.root / "state.json"
        (self.root / "summaries").mkdir()
        for name in review.DOCUMENTS:
            (self.root / "summaries" / name).write_text("Before\n", encoding="utf-8")
        self.document = self.root / "summaries" / review.DOCUMENTS[1]
        self.mock_root = patch.object(review, "ROOT", self.root)
        self.mock_location = patch.object(
            review, "checked_location",
            return_value={"lean_declaration": "lemma example : True", "scope_variables": "",
                          "source_sha256": "lean-hash"})
        for mock in (self.mock_root, self.mock_location):
            mock.start()
            self.addCleanup(mock.stop)
        self.state = review.initial_state()
        self.gap = review.ready_gap(self.state)
        self.round = self.root / "round-1"
        self.round.mkdir()

    def run_round(self, verdict, compile_ok=True):
        draft = {"status": "drafted", "old_text": "Before", "new_text": "Complete proof",
                 "feedback": "", "dependencies": []}
        with (patch.object(review, "model", side_effect=[draft, verdict]) as model,
              patch.object(review, "compile_documents", return_value=compile_ok)):
            review.run_round(self.state_file, self.state, self.gap, self.round)
        return model

    def test_blocked_gap_resumes_with_its_new_dependency(self):
        review.save_retry(self.state_file, self.state, self.gap)
        child = {"name": "besselInput", "source": "src/New/Input.lean", "line": 3,
                 "goal": "The normalized kernel has the required integral."}
        with patch.object(review, "model", return_value={
                "status": "blocked", "dependencies": [child], "feedback": "Missing integral."}):
            review.run_round(self.state_file, self.state, self.gap, self.round)
        saved = json.loads(self.state_file.read_text())
        self.assertEqual(review.ready_gap(saved)["name"], child["name"])
        saved["gaps"][child["name"]]["status"] = "closed"
        self.assertEqual(review.ready_gap(saved)["name"], self.gap["name"])
        self.assertEqual(saved["gaps"][self.gap["name"]]["feedback"], "Missing integral.")
        self.assertEqual(self.document.read_text(), "Before\n")

    def test_cycle_leaves_queue_unchanged(self):
        child = {"name": "besselInput", "source": "src/New/Input.lean", "line": 3,
                 "goal": "The normalized kernel has the required integral."}
        review.defer(self.state, self.gap, [child])
        child_gap = review.ready_gap(self.state)
        with self.assertRaisesRegex(ValueError, "循环依赖"):
            review.defer(self.state, child_gap, [self.gap])
        self.assertEqual(child_gap["needs"], [])

    def test_legacy_dependencies_need_review_before_blocking(self):
        first, second = list(self.state["gaps"].values())[:2]
        first["needs"] = [second["name"]]
        self.assertIs(review.ready_gap(self.state), first)

        review.defer(self.state, first, [second])
        self.assertIs(review.ready_gap(self.state), second)

    def test_adequate_sketch_can_close_without_writing_more_detail(self):
        draft = {"status": "already_present", "old_text": "", "new_text": "",
                 "feedback": "The sketch and cited lemma give the estimate.", "dependencies": []}
        verdict = {"closes": True, "issues": [], "dependencies": [],
                   "reasoning": "The cited lemma applies and gives the omitted estimate."}
        with (patch.object(review, "model", side_effect=[draft, verdict]),
              patch.object(review, "compile_documents", return_value=True),
              patch.object(review, "atomic_write", wraps=review.atomic_write) as write):
            review.run_round(self.state_file, self.state, self.gap, self.round)

        self.assertEqual(self.gap["status"], "closed")
        self.assertEqual(self.document.read_text(), "Before\n")
        self.assertNotIn(self.document, [entry.args[0] for entry in write.call_args_list])

    def test_review_approval_publishes_and_closes(self):
        model = self.run_round({"closes": True, "issues": [], "dependencies": [],
                                "reasoning": "The candidate proves the statement."})
        self.assertEqual([call.args[1] for call in model.call_args_list], ["draft", "review"])
        self.assertEqual(self.document.read_text(), "Complete proof\n")
        saved = json.loads(self.state_file.read_text())
        self.assertEqual(saved["gaps"][self.gap["name"]]["status"], "closed")
        self.assertIsNone(saved["integration"])

    def test_rejection_preserves_original_document_and_feedback(self):
        self.run_round({"closes": False, "issues": ["Missing estimate."],
                        "dependencies": [], "reasoning": "Only a conditional argument."})
        self.assertEqual(self.document.read_text(), "Before\n")
        self.assertEqual(self.gap["status"], "open")
        self.assertIn("Missing estimate.", self.gap["feedback"])
        self.assertTrue((self.round / "candidate" / self.gap["document"]).is_file())
        saved = json.loads(self.state_file.read_text())
        self.assertNotEqual(review.ready_gap(saved)["name"], self.gap["name"])

    def test_failed_compilation_stays_open_before_review(self):
        model = self.run_round(None, compile_ok=False)
        self.assertEqual(model.call_count, 1)
        self.assertIn("XeLaTeX", self.gap["feedback"])
        self.assertEqual(self.document.read_text(), "Before\n")
        saved = json.loads(self.state_file.read_text())
        self.assertNotEqual(review.ready_gap(saved)["name"], self.gap["name"])

    def test_invalid_candidates_rotate_across_invocations(self):
        first, second = list(self.state["gaps"].values())[:2]
        self.state["gaps"] = {gap["name"]: gap for gap in (first, second)}
        review.save(self.state_file, self.state)
        targets = []

        def reject_candidate(state_file, state, gap, directory):
            targets.append(gap["name"])
            raise ValueError("Invalid candidate")

        with (patch("sys.argv", ["review", "--run-dir", str(self.root)]),
              patch("builtins.print"),
              patch.object(review, "current_pdf_pages", return_value={}),
              patch.object(review, "run_round", side_effect=reject_candidate)):
            for _ in range(4):
                self.assertEqual(review.main(), 1)

        self.assertEqual(targets, [first["name"], second["name"], first["name"], second["name"]])
        saved = json.loads(self.state_file.read_text())
        self.assertEqual(saved["gaps"][first["name"]]["feedback"], "Invalid candidate")

    def test_each_round_reports_current_pdf_pages(self):
        rounds = []

        def finish_round(state_file, state, gap, directory):
            rounds.append(directory)
            if len(rounds) == 2:
                self.document.write_text("Published proof\n")
                gap.update(status="closed", review=str(directory))

        core, main = (Path(name).with_suffix(".pdf").name for name in review.DOCUMENTS)
        with (patch("sys.argv", ["review", "--run-dir", str(self.root), "--max-rounds", "3"]),
              patch("builtins.print") as output,
              patch.object(review, "run_round", side_effect=finish_round),
              patch.object(review, "current_pdf_pages",
                           side_effect=[{core: 30, main: 40}, {core: 30, main: 42}]) as count):
            self.assertEqual(review.main(), 1)

        self.assertEqual(count.call_args_list, [
            call(rounds[0], dict.fromkeys(review.DOCUMENTS, b"Before\n"), accepted=False),
            call(rounds[1], {review.DOCUMENTS[0]: b"Before\n",
                             review.DOCUMENTS[1]: b"Published proof\n"}, accepted=True),
        ])
        for number, main_pages in enumerate((40, 42, 42), start=1):
            output.assert_any_call(f"第 {number} 轮 PDF 页数：{core} 30 页，{main} {main_pages} 页",
                                   flush=True)

    def test_interrupted_integration_does_not_overwrite_external_changes(self):
        verdict = {"closes": True, "issues": [], "dependencies": [], "reasoning": "Closed."}
        with (patch.object(review, "integrate", side_effect=InterruptedError),
              self.assertRaises(InterruptedError)):
            self.run_round(verdict)
        saved = json.loads(self.state_file.read_text())
        self.document.write_text("User edit\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "已变化"):
            review.integrate(self.state_file, saved)
        self.assertEqual(self.document.read_text(), "User edit\n")
        # Simulate a restart after the already-approved text was atomically installed.
        self.document.write_text("Complete proof\n", encoding="utf-8")
        review.integrate(self.state_file, saved)
        self.assertEqual(saved["gaps"][self.gap["name"]]["status"], "closed")


if __name__ == "__main__":
    unittest.main()
