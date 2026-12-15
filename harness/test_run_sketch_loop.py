"""Exercise the parent-gap-child review sequence without calling Codex."""

import json
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from harness import run_sketch_loop as loop


def sketch(numbers: list[int]) -> str:
    items = "\n".join(f"\\paragraph{{Gap {n}.}} Prove assertion {n}." for n in numbers)
    return ("\\documentclass{article}\n\\begin{document}\n"
            "\\section*{Main line} The gaps imply the target.\n"
            f"\\section*{{Gaps to prove independently}}\n{items}\n"
            "\\section*{Allowed facts}\\begin{itemize}\\end{itemize}\n\\end{document}\n")


def proof() -> str:
    return ("\\documentclass{article}\n\\begin{document}\n"
            "\\section*{Main line} A complete proof of the stated gap.\n"
            "\\section*{Allowed facts}\\begin{itemize}\\end{itemize}\n\\end{document}\n")


class SketchLoopTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("jq"), "jq required by review runner")
    def test_combined_review_uses_one_call_and_returns_separate_verdicts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/prompts").mkdir(parents=True)
            (root / "harness/reviews").mkdir()
            runner = root / "harness/run_account_informal_review.sh"
            shutil.copy2(loop.REVIEWER, runner)
            (root / "harness/prompts/combined_review_verdict.schema.json").write_text("{}")
            proof_path = root / "harness/proof.tex"
            proof_path.write_text(proof(), encoding="utf-8")
            proof_path.with_suffix(".json").write_text(json.dumps({
                "schema": "informal-proof-sketch/v6", "target": "Target.goal",
                "gap_count": 0, "sketch_sha256": loop.digest(proof_path.read_bytes()),
                "fact_audit_status": "pending_combined"}))
            facts_path = root / "harness/facts.json"
            facts_path.write_text("[]", encoding="utf-8")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            calls = root / "calls.txt"
            fake = bin_dir / "codex"
            fake.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
pathlib.Path(os.environ['FAKE_CALLS']).open('a').write('call\\n')
assert sys.argv[sys.argv.index('--output-schema') + 1].endswith('combined_review_verdict.schema.json')
answer = pathlib.Path(sys.argv[sys.argv.index('--output-last-message') + 1])
answer.write_text(json.dumps({'fact_verdicts': [], 'conditional_argument_closes': True,
  'conditional_argument': 'Closes.', 'gap_reviews': [], 'full_argument_closes': True,
  'full_argument': 'Closes.', 'issues': [], 'repair_suggestions': [],
  'target_proof_used': False, 'source_lookups': []}))
print(json.dumps({'type': 'turn.completed'}))
""")
            fake.chmod(0o755)
            env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_CALLS": str(calls)}
            round_dir = root / "round"
            round_dir.mkdir()
            with (patch.object(loop, "ROOT", root), patch.object(loop, "REVIEWER", runner),
                  patch.dict(os.environ, env)):
                verdict = loop.review_sketch(proof_path, round_dir, [],
                                             audit_facts_file=facts_path)
            self.assertEqual(calls.read_text(), "call\n")
            self.assertEqual(verdict["fact_verdicts"], [])
            self.assertTrue(verdict["full_argument_closes"])
            self.assertIn("independently check every Allowed fact",
                          (root / verdict["review_dir"] / "input.txt").read_text())

    @unittest.skipUnless(shutil.which("jq"), "jq required by review runner")
    def test_review_runner_records_tools_and_rejects_failed_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/prompts").mkdir(parents=True)
            (root / "harness/reviews").mkdir()
            runner = root / "harness/run_account_informal_review.sh"
            shutil.copy2(loop.REVIEWER, runner)
            (root / "harness/prompts/review_verdict.schema.json").write_text("{}")
            proof_path = root / "harness/proof.tex"
            proof_path.write_text(proof(), encoding="utf-8")
            proof_path.with_suffix(".json").write_text(json.dumps({
                "schema": "informal-proof-sketch/v6", "target": "Target.goal",
                "gap_count": 0, "sketch_sha256": loop.digest(proof_path.read_bytes()),
                "fact_audit_status": "passed"}))
            bin_dir = root / "bin"
            bin_dir.mkdir()
            fake = bin_dir / "codex"
            fake.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
answer = pathlib.Path(sys.argv[sys.argv.index('--output-last-message') + 1])
answer.write_text('{}')
print(json.dumps({'type': 'item.completed', 'item': {'type': 'command_execution',
    'command': 'rg Data.primeSum', 'exit_code': int(os.environ['FAKE_TOOL_EXIT']),
    'status': 'completed' if os.environ['FAKE_TOOL_EXIT'] == '0' else 'failed'}}))
print(json.dumps({'type': 'turn.completed'}))
""")
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", FAKE_TOOL_EXIT="0")
            success = subprocess.run(["bash", str(runner), "--structured", str(proof_path)],
                                     capture_output=True, text=True, env=env)
            self.assertEqual(success.returncode, 0, success.stderr)
            review_dir = Path(next(line.removeprefix("Results: ") for line in
                                   success.stdout.splitlines() if line.startswith("Results: ")))
            self.assertTrue(json.loads((review_dir / "audit.json").read_text())["clean"])
            self.assertIn("command_execution", (review_dir / "tool_events.jsonl").read_text())
            env["FAKE_TOOL_EXIT"] = "2"
            failure = subprocess.run(["bash", str(runner), "--structured", str(proof_path)],
                                     capture_output=True, text=True, env=env)
            self.assertNotEqual(failure.returncode, 0)
            review_dir = Path(next(line.removeprefix("Results: ") for line in
                                   failure.stdout.splitlines() if line.startswith("Results: ")))
            self.assertFalse(json.loads((review_dir / "audit.json").read_text())["clean"])
            env["FAKE_TOOL_EXIT"] = "0"
            blind = subprocess.run(["bash", str(runner), "--structured", "--blind-review",
                                    str(proof_path)], capture_output=True, text=True, env=env)
            self.assertNotEqual(blind.returncode, 0)
            review_dir = Path(next(line.removeprefix("Results: ") for line in
                                   blind.stdout.splitlines() if line.startswith("Results: ")))
            audit = json.loads((review_dir / "audit.json").read_text())
            self.assertEqual(audit["review_mode"], "blind")
            self.assertFalse(audit["clean"])
            metadata = json.loads(proof_path.with_suffix(".json").read_text())
            metadata["fact_audit_status"] = "failed"
            proof_path.with_suffix(".json").write_text(json.dumps(metadata))
            blocked = subprocess.run(["bash", str(runner), "--structured", str(proof_path)],
                                     capture_output=True, text=True, env=env)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("Allowed facts audit must pass", blocked.stderr)

    def test_source_review_accepts_logged_lookup_and_rejects_target_proof(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            review_dir = root / "harness/reviews/review"
            review_dir.mkdir(parents=True)
            round_dir = root / "round"
            round_dir.mkdir()
            (review_dir / "audit.json").write_text(json.dumps({
                "review_mode": "source_assisted", "clean": True, "tool_event_count": 2}))
            (review_dir / "tool_events.jsonl").write_text(
                '{"type":"item.completed","item":{"type":"command_execution"}}\n')
            answer = {"conditional_argument_closes": True,
                      "conditional_argument": "The argument closes.", "gap_reviews": [],
                      "full_argument_closes": True, "full_argument": "The argument closes.",
                      "issues": [], "repair_suggestions": [], "target_proof_used": False,
                      "source_lookups": [{"declaration": "Data.primeSum",
                                          "source": "src/New/Data.lean", "purpose": "expand sum",
                                          "step": "first equality", "finding": "finite sum"}]}
            (review_dir / "answer.json").write_text(json.dumps(answer))
            result = subprocess.CompletedProcess([], 0, f"Results: {review_dir}\n", "")
            with patch.object(loop, "ROOT", root), patch.object(loop.subprocess, "run",
                                                    return_value=result):
                verdict = loop.review_sketch(root / "proof.tex", round_dir, [])
                self.assertEqual(verdict["review_mode"], "source_assisted")
                self.assertEqual(verdict["source_lookups"], answer["source_lookups"])
                saved_lookups = answer["source_lookups"]
                answer["source_lookups"] = []
                (review_dir / "answer.json").write_text(json.dumps(answer))
                with self.assertRaisesRegex(ValueError, "do not match tool activity"):
                    loop.review_sketch(root / "proof.tex", round_dir, [])
                answer["source_lookups"] = saved_lookups
                answer["target_proof_used"] = True
                (review_dir / "answer.json").write_text(json.dumps(answer))
                with self.assertRaisesRegex(ValueError, "target proof"):
                    loop.review_sketch(root / "proof.tex", round_dir, [])
                answer["target_proof_used"] = False
                (review_dir / "answer.json").write_text(json.dumps(answer))
                (review_dir / "audit.json").write_text(json.dumps({
                    "review_mode": "source_assisted", "clean": False}))
                with self.assertRaisesRegex(RuntimeError, "completion audit"):
                    loop.review_sketch(root / "proof.tex", round_dir, [])

    def test_resume_uses_frozen_root_verdict_and_expands_its_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            prompt = root / "prompt.md"
            prompt.write_text("Write a sketch.\n", encoding="utf-8")
            overall_prompt = root / "overall.md"
            overall_prompt.write_text("Decide the next step.\n", encoding="utf-8")
            run_dir = root / "harness/runs/prior"
            review_dir = run_dir / "round_01/review_01"
            review_dir.mkdir(parents=True)
            frozen = run_dir / "round_01/root.tex"
            frozen.write_text(sketch([1]), encoding="utf-8")
            frozen.with_suffix(".json").write_text(json.dumps({
                "sketch_sha256": loop.digest(frozen.read_bytes()),
                "review_status": "review_failed"}), encoding="utf-8")
            verdict = {"gap_reviews": [{"number": 1, "status": "not proved",
                                       "proof": "Attempt."}],
                       "conditional_argument_closes": True,
                       "conditional_argument": "Assuming Gap 1, the goal follows.",
                       "full_argument_closes": False, "full_argument": "Gap 1 remains.",
                       "review_dir": "harness/reviews/old"}
            (review_dir / "verdict.json").write_text(json.dumps(verdict), encoding="utf-8")
            run_path = run_dir / "run.json"
            run_path.write_text(json.dumps({
                "schema": "informal-sketch-loop/v6", "target": "Target.target",
                "source": "Target.lean", "source_sha256": loop.digest(source.read_bytes()),
                "summarizer_prompt_sha256": loop.digest(prompt.read_bytes()),
                "overall_prompt_sha256": loop.digest(overall_prompt.read_bytes()),
                "max_rounds": 1, "max_depth": 4, "status": "round_limit_reached",
                "rounds": [{"number": 1, "depth": 0, "parent_gap": None,
                            "status": "needs_revision", "sketch": "harness/runs/prior/round_01/root.tex",
                            "review": "harness/reviews/old", "gap_numbers": [1]}]
            }), encoding="utf-8")
            generated = []

            def generate(_prompt, _directory, _model, blind=False, source=None):
                generated.append(blind)
                return proof()

            def review(_path, _directory, numbers, _goal_file=None, _facts_file=None):
                return {"gap_reviews": [{"number": n, "status": "proved informally",
                                         "proof": "Proof."} for n in numbers],
                        "conditional_argument_closes": True,
                        "conditional_argument": "The main line closes.",
                        "full_argument_closes": True, "full_argument": "Proof.",
                        "review_dir": "harness/reviews/new"}

            def decide(_prompt, directory, _failed, expandable, _model):
                directory.mkdir()
                (directory / "answer.json").write_text("{}", encoding="utf-8")
                self.assertEqual(expandable, [1])
                return {"action": "expand_gap", "gap_number": 1,
                        "reason": "Expand the saved gap.", "revision_guidance": ""}

            with (patch.object(loop, "ROOT", root), patch.object(loop, "SUMMARIZER", prompt),
                  patch.object(loop, "OVERALL_PROMPT", overall_prompt),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "overall_decide", side_effect=decide),
                  patch.object(loop, "audit_allowed_facts", return_value=(True, [], "")),
                  patch.object(loop, "compile_sketch"),
                  patch.object(loop, "word_count", return_value=20),
                  patch.object(sys, "argv", ["run_sketch_loop.py", "--resume-run",
                                             str(run_path), "--max-rounds", "2"])):
                loop.main()
            saved = json.loads(run_path.read_text(encoding="utf-8"))
            self.assertEqual(generated, [True])
            self.assertEqual(saved["status"], "local_informal_passed")
            self.assertEqual(saved["rounds"][1]["parent_gap"], 1)

    def setUp(self):
        patcher = patch.object(loop, "audit_allowed_facts",
                               side_effect=lambda facts, *_args: (True, facts, ""))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_failed_fact_audit_prevents_gap_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            prompt = root / "prompt.md"
            prompt.write_text("Write a sketch.\n", encoding="utf-8")
            overall_prompt = root / "overall.md"
            overall_prompt.write_text("Decide.\n", encoding="utf-8")
            argv = ["run_sketch_loop.py", "--legacy-sketch-loop", "--source", str(source), "--target", "Target.target",
                    "--max-rounds", "1"]
            with (patch.object(loop, "ROOT", root), patch.object(loop, "SUMMARIZER", prompt),
                  patch.object(loop, "OVERALL_PROMPT", overall_prompt),
                  patch.object(loop, "codex_generate", return_value=sketch([1])),
                  patch.object(loop, "compile_sketch"),
                  patch.object(loop, "word_count", return_value=20),
                  patch.object(loop, "audit_allowed_facts", return_value=(
                      False, [{"kind": "theorem", "audit_status": "claim_mismatch"}],
                      "Claim is stronger than the Lean declaration.")),
                  patch.object(loop, "review_sketch") as review,
                  patch.object(sys, "argv", argv)):
                with redirect_stdout(io.StringIO()):
                    loop.main()
            review.assert_not_called()
            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["rounds"][0]["status"], "invalid_allowed_facts")

    def test_background_allowed_fact_is_rejected_before_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            prompt = root / "prompt.md"
            prompt.write_text("Write a sketch.\n", encoding="utf-8")
            overall_prompt = root / "overall.md"
            overall_prompt.write_text("Decide.\n", encoding="utf-8")
            draft = sketch([1]).replace("\\end{itemize}",
                     "\\item[background: basic] An unproved claim.\\end{itemize}")
            argv = ["run_sketch_loop.py", "--legacy-sketch-loop", "--source", str(source), "--target", "Target.target",
                    "--max-rounds", "1"]
            with (patch.object(loop, "ROOT", root), patch.object(loop, "SUMMARIZER", prompt),
                  patch.object(loop, "OVERALL_PROMPT", overall_prompt),
                  patch.object(loop, "codex_generate", return_value=draft),
                  patch.object(loop, "compile_sketch"),
                  patch.object(loop, "word_count", return_value=20),
                  patch.object(loop, "review_sketch") as review,
                  patch.object(sys, "argv", argv)):
                with redirect_stdout(io.StringIO()):
                    loop.main()
            review.assert_not_called()
            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "round_limit_reached")
            self.assertEqual(record["rounds"][0]["status"], "invalid_sketch")

    def test_blind_proof_rejects_new_gaps(self):
        with patch.object(loop, "word_count", return_value=20):
            with self.assertRaisesRegex(ValueError, "must contain no numbered gaps"):
                loop.validate_sketch(sketch([1]), Path("unused.tex"), allow_no_gaps=True)

    def test_blind_child_proof_passes_without_reading_lean_or_making_new_gaps(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("SECRET_LEAN_PROOF\n", encoding="utf-8")
            prompt = root / "prompt.md"
            prompt.write_text("Write a sketch.\n", encoding="utf-8")
            overall_prompt = root / "overall.md"
            overall_prompt.write_text("Decide.\n", encoding="utf-8")
            generated = []

            def generate(text, _directory, _model, blind=False, source=None):
                generated.append((blind, text))
                if blind:
                    self.assertNotIn("SECRET_LEAN_PROOF", text)
                    self.assertNotIn(str(source), text)
                    return proof()
                return sketch([1])

            def review(_path, _directory, numbers, _goal_file=None, facts_file=None):
                passed = numbers == [] or facts_file is not None
                return {"gap_reviews": [{"number": n,
                         "status": "proved informally" if passed else "not proved",
                         "proof": "A proof."} for n in numbers],
                        "conditional_argument_closes": True,
                        "conditional_argument": "The route closes.",
                        "full_argument_closes": passed,
                        "full_argument": "A complete proof." if passed else "Incomplete.",
                        "issues": [] if passed else ["Gap 1 unproved"],
                        "review_dir": "harness/reviews/fake"}

            def decide(_text, directory, _failed, expandable, _model):
                directory.mkdir()
                (directory / "answer.json").write_text("{}", encoding="utf-8")
                self.assertEqual(expandable, [1])
                return {"action": "expand_gap", "gap_number": 1,
                        "reason": "Try the exact gap.", "revision_guidance": ""}

            argv = ["run_sketch_loop.py", "--legacy-sketch-loop", "--source", str(source), "--target", "Target.target",
                    "--max-rounds", "2"]
            with (patch.object(loop, "ROOT", root), patch.object(loop, "SUMMARIZER", prompt),
                  patch.object(loop, "OVERALL_PROMPT", overall_prompt),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "overall_decide", side_effect=decide),
                  patch.object(loop, "compile_sketch"),
                  patch.object(loop, "word_count", return_value=20),
                  patch.object(sys, "argv", argv)):
                output = io.StringIO()
                with redirect_stdout(output):
                    loop.main()

            self.assertIn("第 1/2 轮] 开始：生成定理草图", output.getvalue())
            self.assertIn("第 1/2 轮] 结束：local_informal_passed", output.getvalue())
            self.assertIn("第 2/2 轮] 开始：盲证 Gap 1", output.getvalue())
            self.assertIn("第 2/2 轮] 结束：local_informal_passed", output.getvalue())

            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "local_informal_passed")
            self.assertEqual([r["mode"] for r in record["rounds"]],
                             ["source_aware_sketch", "blind_no_gap_proof"])
            self.assertEqual([blind for blind, _ in generated], [False, True])

    def test_overall_rejects_expansion_of_an_ineligible_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            schema = root / "decision.schema.json"
            schema.write_text("{}", encoding="utf-8")

            def run(command, **_kwargs):
                answer = Path(command[command.index("--output-last-message") + 1])
                answer.write_text(json.dumps({"action": "expand_gap", "gap_number": 2,
                    "reason": "Try this gap.", "revision_guidance": ""}), encoding="utf-8")
                return subprocess.CompletedProcess(command, 0, '{"type":"turn.completed"}\n', "")

            with (patch.object(loop, "ROOT", root), patch.object(loop, "OVERALL_SCHEMA", schema),
                  patch.object(loop.subprocess, "run", side_effect=run)):
                with self.assertRaisesRegex(ValueError, "ineligible gap 2"):
                    loop.overall_decide("Choose.", root / "decision", [1], [1], None)

    def test_failed_parent_gap_gets_child_sketch_then_parent_is_rechecked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            prompt = root / "prompt.md"
            prompt.write_text("Write a sketch.\n", encoding="utf-8")
            overall_prompt = root / "overall.md"
            overall_prompt.write_text("Decide the next step.\n", encoding="utf-8")
            calls = []
            parent_facts = []

            def generate(text, _round_dir, _model, blind=False, source=None):
                if blind:
                    self.assertNotIn("The complete target source follows", text)
                    return proof()
                return sketch([3, 4] if "child sketch for Gap 1" in text else [1, 2])

            def review(_path, _directory, numbers, goal_file=None, facts_file=None):
                calls.append((numbers, goal_file is not None, facts_file is not None))
                if facts_file is not None:
                    parent_facts.append(facts_file.read_text(encoding="utf-8"))
                if numbers == []:
                    statuses = []
                    closes = False
                elif numbers == [1, 2] and facts_file is None:
                    statuses = ["not proved", "proved informally"]
                    closes = False
                else:
                    statuses = ["proved informally"] * len(numbers)
                    closes = True
                return {"gap_reviews": [
                    {"number": n, "status": status, "proof": "A proof."}
                    for n, status in zip(numbers, statuses)
                ], "conditional_argument_closes": True,
                    "conditional_argument": "Assuming the gaps, the main line closes.",
                    "full_argument_closes": closes, "full_argument": "A complete proof.",
                    "issues": [], "review_dir": "harness/reviews/fake"}

            argv = ["run_sketch_loop.py", "--legacy-sketch-loop", "--source", str(source), "--target", "Target.target",
                    "--max-rounds", "4"]
            def decide(_prompt, directory, failed, expandable, _model):
                directory.mkdir()
                (directory / "answer.json").write_text("{}", encoding="utf-8")
                self.assertEqual(failed, [1])
                self.assertEqual(expandable, [1])
                return {"action": "expand_gap", "gap_number": 1,
                        "reason": "The statement is coherent.", "revision_guidance": ""}

            with (patch.object(loop, "ROOT", root), patch.object(loop, "SUMMARIZER", prompt),
                  patch.object(loop, "OVERALL_PROMPT", overall_prompt),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "overall_decide", side_effect=decide),
                  patch.object(loop, "compile_sketch"),
                  patch.object(loop, "word_count", return_value=20),
                  patch.object(sys, "argv", argv)):
                loop.main()

            self.assertEqual(calls, [([1, 2], False, False),
                                     ([], True, False),
                                     ([3, 4], True, False),
                                     ([1, 2], False, True)])
            self.assertIn("Gap 3 proof:\nA proof.", parent_facts[0])
            self.assertIn("Gap 4 proof:\nA proof.", parent_facts[0])
            self.assertIn("Full argument for the current goal:", parent_facts[0])
            runs = list((root / "harness/runs").glob("*/run.json"))
            self.assertEqual(len(runs), 1)
            record = json.loads(runs[0].read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "local_informal_passed")
            self.assertEqual(record["rounds"][1]["mode"], "blind_no_gap_proof")
            self.assertEqual(record["rounds"][2]["parent_gap"], 1)
            self.assertEqual(record["rounds"][2]["gap_numbers"], [3, 4])
            self.assertEqual(record["rounds"][0]["overall_decisions"][0]["action"], "expand_gap")

    def test_overall_can_revise_a_gap_in_the_parent_sketch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            prompt = root / "prompt.md"
            prompt.write_text("Write a sketch.\n", encoding="utf-8")
            overall_prompt = root / "overall.md"
            overall_prompt.write_text("Decide the next step.\n", encoding="utf-8")
            generator_prompts = []

            def generate(text, _directory, _model, blind=False, source=None):
                generator_prompts.append(text)
                return sketch([len(generator_prompts)])

            def review(_path, _directory, numbers, _goal_file=None, _facts_file=None):
                passed = numbers == [2]
                return {"gap_reviews": [{"number": numbers[0],
                        "status": "proved informally" if passed else "not proved",
                        "proof": "A proof attempt."}],
                        "conditional_argument_closes": passed,
                        "conditional_argument": ("The main line closes." if passed else
                                                 "The main line lacks a hypothesis even if the gap holds."),
                        "full_argument_closes": passed, "full_argument": "A proof.",
                        "issues": ["Missing hypothesis"] if not passed else [],
                        "review_dir": "harness/reviews/fake"}

            def decide(_prompt, directory, _failed, expandable, _model):
                directory.mkdir()
                (directory / "answer.json").write_text("{}", encoding="utf-8")
                self.assertEqual(expandable, [])
                return {"action": "revise_sketch", "gap_number": 1,
                        "reason": "Gap 1 lacks a hypothesis.",
                        "revision_guidance": "Add the missing hypothesis to the parent route."}

            argv = ["run_sketch_loop.py", "--legacy-sketch-loop", "--source", str(source), "--target", "Target.target",
                    "--max-rounds", "3"]
            with (patch.object(loop, "ROOT", root), patch.object(loop, "SUMMARIZER", prompt),
                  patch.object(loop, "OVERALL_PROMPT", overall_prompt),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "overall_decide", side_effect=decide),
                  patch.object(loop, "compile_sketch"),
                  patch.object(loop, "word_count", return_value=20),
                  patch.object(sys, "argv", argv)):
                loop.main()

            self.assertEqual(len(generator_prompts), 2)
            self.assertIn("Add the missing hypothesis", generator_prompts[1])
            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "local_informal_passed")
            self.assertEqual(record["rounds"][0]["overall_decisions"][0]["action"], "revise_sketch")
            self.assertEqual(record["rounds"][1]["parent_gap"], None)

    def test_parent_overall_reconsiders_after_child_sketch_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            prompt = root / "prompt.md"
            prompt.write_text("Write a sketch.\n", encoding="utf-8")
            overall_prompt = root / "overall.md"
            overall_prompt.write_text("Decide the next step.\n", encoding="utf-8")
            generated = []
            decisions = []

            def generate(text, _directory, _model, blind=False, source=None):
                generated.append(text)
                return proof() if blind else sketch([1 if len(generated) == 1 else
                                                     2 if len(generated) == 3 else 3])

            def review(_path, _directory, numbers, _goal_file=None, _facts_file=None):
                passed = numbers == [3]
                return {"gap_reviews": [{"number": n,
                        "status": "proved informally" if passed else "not proved",
                        "proof": "A proof attempt."} for n in numbers],
                        "conditional_argument_closes": True,
                        "conditional_argument": "Assuming the gap, the main line closes.",
                        "full_argument_closes": passed, "full_argument": "A proof.",
                        "issues": ["Unproved"] if not passed else [],
                        "review_dir": "harness/reviews/fake"}

            def decide(text, directory, failed, _expandable, _model):
                directory.mkdir()
                (directory / "answer.json").write_text("{}", encoding="utf-8")
                decisions.append((failed, "Most recent failed child attempt:\nNone" not in text))
                if failed == [1] and len(decisions) == 1:
                    return {"action": "expand_gap", "gap_number": 1,
                            "reason": "Try a child.", "revision_guidance": ""}
                return {"action": "revise_sketch", "gap_number": failed[0],
                        "reason": "The route needs repair.",
                        "revision_guidance": "Repair the parent route."}

            argv = ["run_sketch_loop.py", "--legacy-sketch-loop", "--source", str(source), "--target", "Target.target",
                    "--max-rounds", "4"]
            with (patch.object(loop, "ROOT", root), patch.object(loop, "SUMMARIZER", prompt),
                  patch.object(loop, "OVERALL_PROMPT", overall_prompt),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "overall_decide", side_effect=decide),
                  patch.object(loop, "compile_sketch"),
                  patch.object(loop, "word_count", return_value=20),
                  patch.object(sys, "argv", argv)):
                loop.main()

            self.assertEqual([number for number, _ in decisions], [[1], [2], [1]])
            self.assertEqual(decisions[-1][1], True)
            self.assertIn("Repair the parent route", generated[3])
            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "local_informal_passed")
            self.assertEqual([round_["parent_gap"] for round_ in record["rounds"]],
                             [None, 1, 1, None])


if __name__ == "__main__":
    unittest.main()
