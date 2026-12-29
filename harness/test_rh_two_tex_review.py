"""Regression checks for manuscript integration and cross-session scheduling."""

import json
import tempfile
import unittest
from pathlib import Path
from threading import Barrier
from unittest.mock import call, patch

from harness import rh_two_tex_review as review


def decision(gap, closes=True, **changes):
    return dict({"name": gap["name"], "closes": closes, "blocked": False, "reasoning": "Checked the bound.",
                 "issues": [], "dependencies": []}, **changes)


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
        self.core = self.root / "summaries" / review.DOCUMENTS[0]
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

    def run_round(self, verdict, compile_ok=True, kinds=("innovation",), covered=(),
                  edits_approved=True, feedback=""):
        edits = [{"kind": kind, "reason": "The wrong exponent invalidates the bound.",
                  "old_text": "Before",
                  "new_text": "Outline" if kind == "framework" else "Complete proof"}
                 for kind in kinds]
        draft = {"status": "drafted" if kinds else "no_edits", "edits": edits,
                 "feedback": feedback, "problem": "An estimate",
                 "covered": [review.goal_record(gap) for gap in covered]}
        if verdict is not None:
            results = verdict if isinstance(verdict, list) else [dict({"blocked": False}, **verdict, name=self.gap["name"])]
            verdict = {"edits_approved": edits_approved, "results": results,
                       "edit_issues": [] if edits_approved else ["Wrong sign in shared text."]}
        with (patch.object(review, "model", side_effect=[draft, verdict]) as model,
              patch.object(review, "compile_documents", return_value=compile_ok)):
            review.run_round(self.state_file, self.state, self.gap, self.round)
        return model

    def test_blocked_gap_resumes_with_its_new_dependency(self):
        self.gap["document"] = self.document.name
        review.save_retry(self.state_file, self.state, self.gap)
        child = {"name": "besselInput", "source": "src/New/Input.lean", "line": 3,
                 "reason": "The pointwise estimate gives no control of the integral at infinity.",
                 "goal": "The normalized kernel has the required integral."}
        model = self.run_round([decision(self.gap, False, dependencies=[child],
                                         reasoning="Missing integral.")], kinds=(),
                               feedback="Unable to solve the pointwise estimate.")
        self.assertEqual(model.call_count, 2)
        self.assertNotIn("Unable to solve", model.call_args_list[1].args[-1])
        saved = json.loads(self.state_file.read_text())
        self.assertEqual(review.ready_gap(saved)["name"], child["name"])
        self.assertNotIn("document", review.ready_gap(saved))
        saved["gaps"][child["name"]]["status"] = "closed"
        self.assertEqual(review.ready_gap(saved)["name"], self.gap["name"])
        self.assertEqual(saved["gaps"][self.gap["name"]]["feedback"], "Missing integral.")
        self.assertEqual(self.document.read_text(), "Before\n")

    def test_no_edits_and_no_solution_can_still_close_after_independent_review(self):
        self.run_round([decision(self.gap)], kinds=(), feedback="Stuck on Lemma X.")
        self.assertEqual(self.gap["status"], "closed")
        self.assertEqual(self.gap["documents"], [])
        self.assertNotIn("Lemma X", self.state["gaps"])

    def test_only_reviewer_can_pause_an_unresolved_goal(self):
        self.run_round([decision(self.gap, False, blocked=True,
                                 reasoning="No identifiable prerequisite.")], kinds=())
        self.assertEqual(self.gap["status"], "blocked")
        self.assertEqual(self.gap["needs"], [])

    def test_unconfirmed_new_targets_and_orphan_dependencies_are_not_registered(self):
        extra = dict(name="extra", source="src/New/A.lean", line=1, goal="Extra claim")
        orphan = dict(extra, name="orphan", line=2, reason="Needed only for extra")
        self.run_round([decision(self.gap), decision(extra, False, dependencies=[orphan])],
                       covered=[extra])
        self.assertEqual(self.gap["status"], "closed")
        self.assertEqual(set(self.state["gaps"]), set(review.initial_state()["gaps"]))
        self.assertEqual(self.document.read_text(), "Complete proof\n")

    def test_reviewer_can_require_new_target_and_its_prerequisite(self):
        extra = dict(name="extra", source="src/New/A.lean", line=1, goal="Extra claim",
                     reason="Required for the integral.")
        child = dict(extra, name="child", line=2, reason="Needed for extra")
        self.run_round([decision(self.gap, False, dependencies=[extra]),
                        decision(extra, False, dependencies=[child])], covered=[extra])
        self.assertEqual(self.gap["needs"], ["extra"])
        self.assertEqual(self.state["gaps"]["extra"]["needs"], ["child"])
        self.assertEqual(review.ready_gap(self.state)["name"], "child")

    def test_missing_edit_reason_rejected_before_compile(self):
        edit = {"kind": "framework", "old_text": "Before", "new_text": "After",
                "reason": "The sign error reverses the inequality."}
        draft = {"status": "drafted", "edits": [edit, dict(edit, kind="innovation", reason=" ")],
                 "problem": "A bound", "covered": [], "feedback": ""}
        with (patch.object(review, "model", return_value=draft),
              patch.object(review, "compile_documents") as compile_documents,
              self.assertRaisesRegex(ValueError, "edits 第 2 项")):
            review.run_round(self.state_file, self.state, self.gap, self.round)
        compile_documents.assert_not_called()
        self.assertEqual(self.state, review.initial_state())

    def test_each_dependency_requires_a_review_reason(self):
        child = dict(name="inputA", source="src/New/Input.lean", line=3,
                     goal="A bound.", reason="The bound is not uniform in the level.")
        with self.assertRaisesRegex(ValueError, "dependencies 第 2 项"):
            self.run_round([decision(self.gap, False, dependencies=[
                child, dict(child, name="inputB", reason=" ")])], kinds=())
        self.assertEqual(self.state, review.initial_state())
        self.assertFalse(self.state_file.exists())

    def test_schemas_separate_edit_and_dependency_authority(self):
        prompts = review.WORKFLOW.parent / "prompts"
        draft = json.loads((prompts / "rh_tex_draft.schema.json").read_text())["properties"]
        verdict = json.loads((prompts / "rh_tex_review.schema.json").read_text())["properties"]
        self.assertNotIn("dependencies", draft)
        self.assertEqual(draft["status"]["enum"], ["drafted", "no_edits"])
        result = verdict["results"]["items"]["properties"]
        for item in (draft["edits"]["items"], result["dependencies"]["items"]):
            self.assertIn("reason", item["required"])
            self.assertEqual(item["properties"]["reason"]["type"], "string")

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

    def test_manual_closure_satisfies_dependency_and_preserves_its_origin(self):
        first, second = list(self.state["gaps"].values())[:2]
        self.state["gaps"] = {item["name"]: item for item in (first, second)}
        review.defer(self.state, first, [second])
        second.update(status="closed", closed_by="manual", manual_reason="Reconstructible.",
                      audit_ref="audit.md#L5")
        self.assertIs(review.ready_gap(self.state), first)
        with self.assertRaisesRegex(ValueError, "已关闭"):
            review.defer(self.state, first, [second])
        model = self.run_round({"closes": True, "issues": [], "dependencies": [],
                                "reasoning": "Correct."})
        for entry in model.call_args_list:
            self.assertIn(second["name"], entry.args[-1])
            self.assertIn("manual_reason 和 audit_ref", entry.args[-1])
        saved = json.loads(self.state_file.read_text())
        self.assertEqual(saved["gaps"][second["name"]], second)
        self.assertIsNone(review.ready_gap(saved))
        self.assertIn("已关闭 2/2 个已登记缺口，其中独立复核关闭 1 项，人工关闭 1 项",
                      review.closure_summary(saved))
        with (patch("sys.argv", ["review", "--run-dir", str(self.root), "--dry-run"]),
              patch("builtins.print") as output):
            self.assertEqual(review.main(), 0)
        output.assert_any_call("closed", second["name"], "人工关闭")
        output.assert_any_call(review.closure_summary(saved))

    def test_role_specific_prompts(self):
        model = self.run_round([decision(self.gap)])
        draft, verdict = [entry.args[-1] for entry in model.call_args_list]
        self.assertIn("核实完整推导和相关前置引理", draft)
        self.assertNotIn("补齐整段推导", draft)
        self.assertNotIn("dependencies", draft)
        for text in ("模拟一流数学家阅读证明时的判断",
                     "仅凭两份文稿和 Mathlib、`src/Lib` 的已证背景",
                     "无需想出或描述证明思路",
                     "只有具体数学理由足以怀疑现有材料不足时，才登记缺口",
                     "两稿与允许的背景合用后为何仍可能达不到所需强度",
                     "局部复核不得仅据此要求补写、登记依赖或标为 `blocked`",
                     "只保留必要依赖，不重复要求上游补写",
                     "必要前提均已通过或同轮通过",
                     "先按上述判据独立判断，再对照 Lean",
                     "不列入 issues 或 dependencies"):
            self.assertIn(text, verdict)
            self.assertNotIn(text, draft)
        self.assertNotIn("简述证明思路", verdict)
        self.assertNotIn("论证路线可重建", verdict)
        for prompt in (draft, verdict):
            self.assertIn("先决定要不要写，再决定写在哪一稿", prompt)
            self.assertIn("未证前提须在使用处明示", prompt)
            self.assertIn("判断新数学时，主要看关键想法有多难发现", prompt)
            self.assertIn("暂时没想到某一步，不能单独作为判定新数学的依据", prompt)

    def test_invalid_workflow_stops_before_model_call(self):
        workflow = self.root / "workflow.md"
        original = review.WORKFLOW.read_text(encoding="utf-8")
        for index, marker in enumerate(("<!-- prompt:criteria -->", "<!-- /prompt:innovation -->")):
            workflow.write_text(original.replace(marker, ""), encoding="utf-8")
            directory = self.root / f"invalid-{index}"
            directory.mkdir()
            with (self.subTest(marker=marker), patch.object(review, "WORKFLOW", workflow),
                  patch.object(review, "model") as model):
                with self.assertRaisesRegex(RuntimeError, "提示词段落"):
                    review.run_round(self.state_file, self.state, self.gap, directory)
                model.assert_not_called()

    def test_adequate_sketch_can_close_without_writing_more_detail(self):
        draft = {"status": "no_edits", "edits": [], "problem": "A bound", "covered": [],
                 "feedback": "Unsure if the sketch suffices."}
        verdict = {"edits_approved": True, "edit_issues": [], "results": [
            {"name": self.gap["name"], "closes": True, "blocked": False, "issues": [], "dependencies": [],
             "reasoning": "The cited lemma applies and gives the omitted estimate."}]}
        with (patch.object(review, "model", side_effect=[draft, verdict]),
              patch.object(review, "compile_documents", return_value=True),
              patch.object(review, "atomic_write", wraps=review.atomic_write) as write):
            review.run_round(self.state_file, self.state, self.gap, self.round)

        self.assertEqual(self.gap["status"], "closed")
        self.assertEqual(self.gap["documents"], [])
        self.assertEqual(self.document.read_text(), "Before\n")
        self.assertNotIn(self.document, [entry.args[0] for entry in write.call_args_list])

    def test_review_approval_publishes_and_closes(self):
        model = self.run_round({"closes": True, "issues": [], "dependencies": [],
                                "reasoning": "The candidate proves the statement."})
        self.assertEqual([call.args[1] for call in model.call_args_list], ["draft", "review"])
        self.assertEqual(self.document.read_text(), "Complete proof\n")
        self.assertEqual(self.core.read_text(), "Before\n")
        saved = json.loads(self.state_file.read_text())
        self.assertEqual(saved["gaps"][self.gap["name"]]["status"], "closed")
        self.assertIsNone(saved["integration"])

    def test_one_problem_closes_siblings_and_parent_in_one_review(self):
        first, second, parent = list(self.state["gaps"].values())[:3]
        review.defer(self.state, parent, [first, second])
        model = self.run_round([decision(parent), decision(second), decision(first)],
                               covered=[second, parent])
        self.assertEqual([entry.args[1] for entry in model.call_args_list], ["draft", "review"])
        for gap in (first, second, parent):
            for entry in model.call_args_list:
                self.assertIn(gap["name"], entry.args[-1])
            self.assertEqual(gap["review"], str(self.round))
            self.assertEqual(gap["problem"], "An estimate")
            self.assertEqual(gap["status"], "closed")
        self.assertEqual(self.document.read_text(), "Complete proof\n")
        self.assertNotIn("本轮只处理给定的引理", model.call_args_list[0].args[-1])

    def test_partial_approval_preserves_transitive_waits_and_individual_feedback(self):
        first, second, parent, outer = list(self.state["gaps"].values())[:4]
        review.defer(self.state, parent, [first, second])
        review.defer(self.state, outer, [parent])
        self.run_round([decision(outer), decision(first), decision(parent),
                        decision(second, False, issues=["Need the lower bound."])],
                       covered=[second, parent, outer])
        self.assertEqual(first["status"], "closed")
        self.assertEqual(self.document.read_text(), "Complete proof\n")
        self.assertIn("lower bound", second["feedback"])
        self.assertNotIn("lower bound", first["feedback"])
        for item in (second, parent, outer):
            self.assertEqual(item["status"], "open")
            self.assertNotIn("review", item)

    def test_new_claim_can_pass_while_anchor_waits_for_another_dependency(self):
        child = dict(name="aux", source="src/New/A.lean", line=1, goal="Integral estimate")
        missing = dict(child, name="missing", line=2, reason="Uniformity is missing.")
        self.run_round([decision(child), decision(self.gap, False, dependencies=[missing])],
                       covered=[child])
        saved = json.loads(self.state_file.read_text())
        self.assertEqual(saved["gaps"]["aux"]["status"], "closed")
        self.assertEqual(self.gap["needs"], ["missing"])
        self.assertEqual(self.gap["status"], "open")
        self.assertEqual(saved["gaps"]["missing"]["status"], "open")
        self.assertEqual(self.document.read_text(), "Complete proof\n")

    def test_bad_shared_edit_blocks_all_publication(self):
        first, second = list(self.state["gaps"].values())[:2]
        with patch("builtins.print") as output:
            self.run_round([decision(first, False), decision(second)], covered=[second], edits_approved=False)
        output.assert_any_call("共同补文未获批准，单项复核通过 1/2，均未合入。Wrong sign in shared text.",
                               flush=True)
        self.assertEqual(self.document.read_text(), "Before\n")
        for gap in (first, second):
            self.assertEqual(gap["status"], "open")
            self.assertIn("Wrong sign", gap["feedback"])

    def test_missing_extra_duplicate_or_empty_verdict_cannot_publish(self):
        first, second, third = list(self.state["gaps"].values())[:3]
        for i, rest in enumerate([[], [decision(third)], [decision(second), decision(second)],
                                  [decision(second, reasoning=" ")]]):
            self.round = self.root / f"invalid-batch-{i}"
            self.round.mkdir()
            with self.subTest(rest=rest), self.assertRaises(ValueError):
                self.run_round([decision(first), *rest], covered=[second])
            self.assertEqual(self.state, review.initial_state())
            self.assertFalse(self.state_file.exists())
            self.assertEqual(self.document.read_text(), "Before\n")

    def test_covered_cannot_reopen_manual_item_or_repeat_anchor(self):
        first, second = list(self.state["gaps"].values())[:2]
        second.update(status="closed", closed_by="manual")
        for i, covered in enumerate([[first], [second]]):
            self.round = self.root / f"bad-claim-{i}"
            self.round.mkdir()
            with self.subTest(covered=covered), self.assertRaises(ValueError):
                self.run_round(None, covered=covered)
            self.assertFalse(self.state_file.exists())
            self.assertEqual(second["closed_by"], "manual")

    def test_batch_resume_checks_each_lean_source_before_writing(self):
        first, second = list(self.state["gaps"].values())[:2]
        with (patch.object(review, "integrate", side_effect=InterruptedError),
              self.assertRaises(InterruptedError)):
            self.run_round([decision(first), decision(second)], covered=[second])
        saved = json.loads(self.state_file.read_text())
        with (patch.object(review, "checked_location", side_effect=[
                {"source_sha256": "lean-hash"}, {"source_sha256": "changed"}]),
              self.assertRaisesRegex(ValueError, "Lean 源码已变化")):
            review.integrate(self.state_file, saved)
        self.assertEqual(self.document.read_text(), "Before\n")
        review.integrate(self.state_file, saved)
        for gap in (first, second):
            self.assertEqual(saved["gaps"][gap["name"]]["status"], "closed")

    def test_multiple_edits_use_original_offsets_and_reject_overlap(self):
        original = {self.core.name: b"Outline End"}
        edit = {"kind": "framework", "old_text": "Outline", "new_text": "End of proof"}
        draft = {"status": "drafted", "edits": [edit, dict(edit, old_text="End", new_text="!")]}
        self.assertEqual(review.candidate_documents(original, draft)[self.core.name],
                         b"End of proof !")
        draft["edits"][1]["old_text"] = "line End"
        with self.assertRaisesRegex(ValueError, "重叠"):
            review.candidate_documents(original, draft)

    def test_framework_can_override_legacy_destination(self):
        self.gap["document"] = self.document.name
        model = self.run_round({"closes": True, "issues": [], "dependencies": [],
                                "reasoning": "The main implication is now clear."},
                               kinds=("framework",))
        self.assertNotIn('"document":', model.call_args_list[0].args[-1])
        self.assertEqual(self.core.read_text(), "Outline\n")
        self.assertEqual(self.document.read_text(), "Before\n")
        self.assertEqual(self.gap["documents"], [self.core.name])

    def test_mixed_edits_check_both_files_before_publication_and_resume(self):
        verdict = {"closes": True, "issues": [], "dependencies": [], "reasoning": "Closed."}
        with (patch.object(review, "integrate", side_effect=InterruptedError),
              self.assertRaises(InterruptedError)):
            self.run_round(verdict, kinds=("framework", "innovation"))
        saved = json.loads(self.state_file.read_text())
        self.document.write_text("User edit\n")
        with self.assertRaisesRegex(ValueError, "已变化"):
            review.integrate(self.state_file, saved)
        self.assertEqual(self.core.read_text(), "Before\n")
        self.assertEqual(self.document.read_text(), "User edit\n")
        self.document.write_text("Before\n")
        self.core.write_text("Outline\n")  # Only the first file was installed before restart.
        review.integrate(self.state_file, saved)
        self.assertEqual(self.core.read_text(), "Outline\n")
        self.assertEqual(self.document.read_text(), "Complete proof\n")
        self.assertEqual(saved["gaps"][self.gap["name"]]["documents"], list(review.DOCUMENTS))

    def test_wrong_or_duplicate_destination_rejected(self):
        originals = {self.core.name: b"Outline", self.document.name: b"Proof"}
        edit = {"kind": "framework", "old_text": "Outline", "new_text": "Updated"}
        for edits in ([], [edit, edit], [dict(edit, kind="innovation")], [dict(edit, kind="bad")]):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                review.candidate_documents(originals, {"status": "drafted", "edits": edits})

    def test_rejection_preserves_original_document_and_feedback(self):
        self.run_round({"closes": False, "issues": ["Missing estimate."],
                        "dependencies": [], "reasoning": "Only a conditional argument."},
                       kinds=("framework", "innovation"))
        self.assertEqual(self.document.read_text(), "Before\n")
        self.assertEqual(self.core.read_text(), "Before\n")
        self.assertEqual(self.gap["status"], "open")
        self.assertIn("Missing estimate.", self.gap["feedback"])
        self.assertTrue((self.round / "candidate" / self.document.name).is_file())
        saved = json.loads(self.state_file.read_text())
        self.assertNotEqual(review.ready_gap(saved)["name"], self.gap["name"])

    def test_failed_compilation_stays_open_before_review(self):
        (self.round / "xelatex.log").write_text("! Extra alignment tab\nl.3815  bad split\n")
        model = self.run_round(None, compile_ok=False)
        self.assertEqual(model.call_count, 1)
        self.assertIn("XeLaTeX", self.gap["feedback"])
        self.assertIn("! Extra alignment tab l.3815", self.gap["feedback"])
        self.assertEqual(self.document.read_text(), "Before\n")
        saved = json.loads(self.state_file.read_text())
        self.assertNotEqual(review.ready_gap(saved)["name"], self.gap["name"])

    def test_compile_failure_reuses_candidate_but_still_requires_review(self):
        self.run_round(None, compile_ok=False)
        directory = self.root / "retry"
        directory.mkdir()
        draft = dict(status="drafted", covered=[], problem="Typesetting", feedback="",
                     edits=[dict(kind="innovation", old_text="Complete proof",
                                 new_text="Fixed proof", reason="Fix alignment")])
        verdict = dict(edits_approved=True, edit_issues=[], results=[decision(self.gap)])
        with (patch.object(review, "model", side_effect=[draft, verdict]) as model,
              patch.object(review, "compile_documents", return_value=True) as compile_docs):
            review.run_round(self.state_file, self.state, self.gap, directory)
        compile_docs.assert_called_once_with(directory, directory / "candidate")
        self.assertEqual([c.args[1] for c in model.call_args_list], ["draft", "review"])
        self.assertEqual((directory / "repair" / self.document.name).read_text(), "Complete proof\n")
        self.assertEqual(self.document.read_text(), "Fixed proof\n")
        self.assertEqual(self.gap["status"], "closed")

    def test_progress_distinguishes_original_and_new_closures(self):
        before = {"old": "open", "waiting": "blocked", "done": "closed"}
        after = dict(before, old="closed", helper="closed", missing="open")
        self.assertEqual(review.progress_summary(before, after),
                         "未关闭 2 → 2 项，关闭原有缺口 1 项（old），新登记并关闭 1 项（helper），新增未关闭 1 项")
        final = dict(after, missing="closed")
        self.assertEqual(review.progress_summary(before, final, names=False),
                         "未关闭 2 → 1 项，关闭原有缺口 1 项，新登记并关闭 2 项，新增未关闭 0 项")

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

    def test_group_ready_siblings_and_parents_once_with_limit(self):
        a, b, parent, grand, root, unrelated, blocked = self.state["gaps"].values()
        review.defer(self.state, parent, [a, b])
        review.defer(self.state, grand, [parent])
        review.defer(self.state, root, [grand])
        blocked["status"] = "blocked"
        group = [g["name"] for g in (a, b, parent, grand)]
        self.assertEqual(review.plan_groups(self.state, set()), [group, [unrelated["name"]]])
        self.assertEqual(review.plan_groups(self.state, set(group)), [[unrelated["name"]]])
        b["status"] = "blocked"
        self.assertEqual(review.plan_groups(self.state, set()), [[a["name"]], [unrelated["name"]]])

    def run_parallel(self, conflict=False):
        first, second = list(self.state["gaps"].values())[:2]
        self.document.write_text("Left Right\n")
        review.save(self.state_file, self.state)
        barrier = Barrier(2, timeout=5)
        anchors = {}
        reviewed = []

        def session(directory, stage, schema, prompt):
            if stage == "draft":
                anchor = first if f'本轮起点：{{"name": "{first["name"]}"' in prompt else second
                anchors[directory] = anchor
                old = "Left" if anchor is first or conflict else "Right"
                barrier.wait()  # Both writers must be running before either can finish.
                return dict(status="drafted", covered=[], problem="Problem", feedback="",
                            edits=[dict(kind="innovation", reason="Correct a sign.",
                                        old_text=old, new_text=anchor["name"])])
            self.assertEqual((directory / "before" / self.document.name).read_bytes(),
                             self.document.read_bytes())
            self.assertNotIn("draft-before", prompt)
            reviewed.append((directory / "candidate" / self.document.name).read_text())
            return dict(edits_approved=True, edit_issues=[], results=[decision(anchors[directory])])

        with (patch("sys.argv", ["review", "--run-dir", str(self.root), "--jobs", "2",
                                 "--max-rounds", "2"]),
              patch.object(review, "model", side_effect=session),
              patch.object(review, "current_pdf_pages", return_value={}),
              patch.object(review, "compile_documents", return_value=True)):
            self.assertEqual(review.main(), 1)
        self.assertCountEqual([g["name"] for g in anchors.values()], [first["name"], second["name"]])
        saved = json.loads(self.state_file.read_text())
        self.assertIsNone(saved["integration"])
        self.assertEqual(self.document.read_text(), reviewed[-1])
        return [saved["gaps"][item["name"]] for item in (first, second)], reviewed

    def test_parallel_rebases_before_independent_review(self):
        (a, b), reviewed = self.run_parallel()
        self.assertEqual(len(reviewed), 2)
        self.assertEqual(reviewed[-1], f"{a['name']} {b['name']}\n")
        self.assertEqual([a["status"], b["status"]], ["closed", "closed"])

    def test_parallel_conflict_retries_without_overwrite(self):
        gaps, reviewed = self.run_parallel(conflict=True)
        self.assertEqual(len(reviewed), 1)
        closed, retry = sorted(gaps, key=lambda g: g["status"])
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(reviewed[-1], closed["name"] + " Right\n")
        self.assertEqual(retry["status"], "open")
        self.assertGreater(retry["retry_order"], 0)

    def test_parallel_cannot_claim_another_groups_anchor(self):
        a, b = list(self.state["gaps"].values())[:2]
        draft = dict(status="no_edits", edits=[], problem="One estimate",
                     covered=[review.goal_record(b)])
        with (patch.object(review, "model", return_value=draft),
              self.assertRaisesRegex(ValueError, "其他组")):
            review.prepare_draft(self.state_file, self.state, [a["name"]], self.round, True)

    def rejected_candidate(self):
        before = review.read_documents(self.root / "summaries")
        review.snapshot(self.round / "before", before)
        edit = dict(kind="innovation", old_text="Before", new_text="Wrong sign", reason="Lemma")
        review.save(self.round / "draft.json", {"edits": [edit]})
        review.save(self.round / "review.json", {"issues": ["Check sign"], "closes": False})
        review.snapshot(self.round / "candidate", review.apply_layers(before, [[edit]]))
        self.gap.update(attempt=str(self.round), feedback="Check sign", retry_order=1)
        self.state["gaps"] = {self.gap["name"]: self.gap}

    def test_repair_legacy_rejection_and_retry_multiple_layers(self):
        self.rejected_candidate()
        self.document.write_text("Before\nIndependent addition\n")
        for index, (old, new) in enumerate([("Wrong", "Correct"), ("sign", "formula")]):
            directory = self.root / f"repair-{index}"
            directory.mkdir()
            draft = dict(status="drafted", covered=[], problem="Formula", feedback="",
                         edits=[dict(kind="innovation", old_text=old, new_text=new, reason="Fix")])
            verdict = dict(edits_approved=bool(index), edit_issues=[] if index else ["Fix formula"],
                           results=[decision(self.gap, bool(index))])
            review.save(directory / "review.json", verdict)
            with (patch.object(review, "model", side_effect=[draft, verdict]) as model,
                  patch.object(review, "compile_documents", return_value=True)):
                review.run_round(self.state_file, self.state, self.gap, directory)
            self.assertIn("局部返修", model.call_args_list[0].args[-1])
            self.assertNotIn("局部返修", model.call_args_list[1].args[-1])
            self.assertIn(old, (directory / "repair" / self.document.name).read_text())
            if not index:
                self.assertEqual(self.document.read_text(), "Before\nIndependent addition\n")
        self.assertEqual(self.document.read_text(), "Correct formula\nIndependent addition\n")
        self.assertEqual(self.gap["status"], "closed")

    def test_repair_no_edits_reviews_only_the_live_text(self):
        self.rejected_candidate()
        self.round = self.root / "retry"
        self.round.mkdir()
        self.run_round([decision(self.gap)], kinds=())
        self.assertTrue((self.round / "repair").exists())
        self.assertEqual((self.round / "candidate" / self.document.name).read_text(), "Before\n")
        self.assertEqual(self.gap["documents"], [])

    def test_repair_stale_anchors_and_tampering_fall_back(self):
        self.rejected_candidate()
        documents = review.read_documents(self.root / "summaries")
        self.assertTrue(review.repair_layers(self.gap, documents))
        stale = dict(documents, **{self.document.name: b"Different"})
        self.assertFalse(review.repair_layers(self.gap, stale))
        (self.round / "candidate" / self.document.name).write_text("Altered")
        self.assertFalse(review.repair_layers(self.gap, documents))

    def test_interrupted_integration_does_not_overwrite_external_changes(self):
        verdict = {"closes": True, "issues": [], "dependencies": [], "reasoning": "Closed."}
        with (patch.object(review, "integrate", side_effect=InterruptedError),
              self.assertRaises(InterruptedError)):
            self.run_round(verdict)
        saved = json.loads(self.state_file.read_text())
        # An older queue recorded only the target document's hash.
        saved["gaps"][self.gap["name"]]["document"] = self.document.name
        saved["integration"]["name"] = saved["integration"].pop("approved")[0]
        saved["integration"]["source_sha256"] = saved["integration"].pop("sources")[self.gap["name"]]
        saved["integration"]["after_sha256"] = saved["integration"]["after_sha256"][self.document.name]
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
