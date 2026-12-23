"""Check the full-proof gate and compression gate without model calls."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import fact_audit
from harness import full_proof_first as full
from harness import run_sketch_loop as loop


def latex(main: str, link: str = "") -> str:
    return ("\\documentclass{article}\n\\usepackage{hyperref}\n"
            "\\begin{document}\n\\section*{Main line}\n" + main + link +
            "\n\\section*{Allowed facts}\n\\end{document}\n")


def bundle(main: str, facts: list[dict] | None = None) -> str:
    proof = latex(main).replace("\\section*{Allowed facts}\n", "")
    return json.dumps({"proof_tex": proof, "allowed_facts": facts or []})


class FullProofFirstTest(unittest.TestCase):
    def test_bad_fact_location_retries_same_frozen_proof(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            (root / "src").mkdir()
            source = root / "src/Target.lean"
            source.write_text("theorem target : True := trivial\n")
            (root / "src/Support.lean").write_text("\nlemma helper : True := trivial\n")
            prompt = root / "prompt.md"
            prompt.write_text("Draft")
            fact = {"lean_name": "helper", "claim": "True"}
            reviewed_proofs = []

            def prepare(facts, _target, audit_dir):
                audit_dir.mkdir()
                return facts, ""

            def review(proof, _directory, _numbers, evidence, *_args):
                reviewed_proofs.append(proof.read_bytes())
                if len(reviewed_proofs) == 2:
                    self.assertIn("invalid source locations", evidence.read_text())
                return {"fact_verdicts": [{"lean_name": "helper", "status": "entailed",
                                          "reason": "The lemma proves True.",
                                          "source": "src/Support.lean", "line": len(reviewed_proofs)}],
                        "gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "Closes.", "full_argument_closes": True,
                        "full_argument": "Closes.", "issues": [],
                        "review_dir": "harness/reviews/mock"}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(fact_audit, "ROOT", root), patch.object(fact_audit.tree, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", prompt), patch.object(full, "COMPRESS_PROMPT", prompt),
                  patch.object(loop, "codex_generate", return_value=bundle("A proof.", [fact])) as generate,
                  patch.object(loop, "compile_sketch"),
                  patch.object(full, "prepare_allowed_facts", side_effect=prepare),
                  patch.object(loop, "review_sketch", side_effect=review)):
                full.main(["--source", str(source), "--target", "target",
                           "--max-rounds", "1", "--proof-only"])
            record = json.loads(next((root / "harness/runs").glob("*/run.json")).read_text())
            generate.assert_called_once()
            self.assertEqual(len(reviewed_proofs), 2)
            self.assertEqual(reviewed_proofs[0], reviewed_proofs[1])
            self.assertEqual(record["status"], "full_proof_review_passed")

    def test_combined_fact_failure_blocks_passing_argument(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            full_prompt = root / "full.md"
            compress_prompt = root / "compress.md"
            full_prompt.write_text("Full proof", encoding="utf-8")
            compress_prompt.write_text("Compress", encoding="utf-8")
            calls = []

            def prepare(_facts, _target, audit_dir):
                audit_dir.mkdir()
                return [{"kind": "theorem", "lean_name": "helper", "claim": "True",
                         "audit_status": "pending_dependency"}], ""

            def review(*_args):
                calls.append("review")
                return {"fact_verdicts": [{"lean_name": "helper", "status": "mismatch",
                                           "reason": "The declaration requires False.",
                                           "source": None, "line": None}],
                        "gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "Closes assuming the fact.",
                        "full_argument_closes": True, "full_argument": "Closes assuming the fact.",
                        "issues": [], "review_dir": "harness/reviews/mock"}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(loop, "codex_generate", return_value=bundle(
                      "A proof.", [{"lean_name": "helper", "claim": "True"}])),
                  patch.object(loop, "compile_sketch"),
                  patch.object(full, "prepare_allowed_facts", side_effect=prepare),
                  patch.object(loop, "review_sketch", side_effect=review)):
                full.main(["--source", str(source), "--target", "target",
                           "--max-rounds", "1", "--proof-only"])
            record = json.loads(next((root / "harness/runs").glob("*/run.json")).read_text())
            attempt = record["proof_attempts"][0]
            self.assertEqual(calls, ["review"])
            self.assertEqual(attempt["status"], "invalid_full_proof")
            self.assertTrue(attempt["argument_review"]["full_argument_closes"])
            self.assertIn("Allowed facts audit failed", attempt["issue"])
            self.assertEqual(record["full_proof_status"], "unresolved")

    def test_latex_repair_compiles_before_audit_without_new_proof_round(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            probe_dir = root / ".verilib/probes"
            probe_dir.mkdir(parents=True)
            (probe_dir / "lean_GRH_test.json").write_text(json.dumps({
                "schema": "probe-lean/extract", "source": {"commit": "test"},
                "data": {"probe:target": {"term-dependencies": ["probe:helper"],
                                          "term-dependencies-external": []}}}))
            full_prompt = root / "full.md"
            compress_prompt = root / "compress.md"
            full_prompt.write_text("Full proof", encoding="utf-8")
            compress_prompt.write_text("Compress", encoding="utf-8")
            calls = []

            def generate(prompt, output, _model, **_kwargs):
                calls.append(("generate", output.name))
                if output.name == "proof_01":
                    self.assertIn("Project declarations referenced by the elaborated proof: helper",
                                  prompt)
                if output.name == "proof_01":
                    return bundle(r"A proof with \\badcommand.")
                self.assertIn("LaTeX log tail", prompt)
                self.assertIn(r"\\badcommand", prompt)
                return bundle("A corrected proof.")

            def compile_proof(path):
                calls.append(("compile", path.parent.name))
                if path.parent.name == "proof_01":
                    path.with_suffix(".log").write_text("Undefined control sequence: badcommand")
                    raise ValueError(f"LaTeX compilation failed; inspect {path.with_suffix('.log')}")

            def review(*_args, **_kwargs):
                calls.append(("review", ""))
                return {"fact_verdicts": [], "gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "Closes.", "full_argument_closes": True,
                        "full_argument": "Closes.", "issues": [],
                        "review_dir": "harness/reviews/mock", "review_mode": "source_assisted",
                        "source_lookups": [{"declaration": "Target.helper",
                                            "source": "Target.lean", "purpose": "expand",
                                            "step": "first", "finding": "true"}],
                        "review_audit": "harness/reviews/mock/audit.json",
                        "tool_events": "harness/reviews/mock/tool_events.jsonl"}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "compile_sketch", side_effect=compile_proof),
                  patch.object(loop, "review_sketch", side_effect=review)):
                full.main(["--source", str(source), "--target", "target",
                           "--max-rounds", "1", "--proof-only"])
            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual([name for name, _ in calls],
                             ["generate", "compile", "generate", "compile", "review"])
            self.assertEqual(len(record["proof_attempts"]), 1)
            self.assertEqual(record["proof_attempts"][0]["latex_repairs"][0]["status"],
                             "compiled")
            self.assertEqual(record["full_proof_status"], "review_passed")
            self.assertEqual(record["proof_attempts"][0]["review_mode"], "source_assisted")
            self.assertEqual(record["proof_attempts"][0]["source_lookups"][0]["declaration"],
                             "Target.helper")

    def test_render_accepts_unicode_lean_names(self):
        document, facts = full.render_full_bundle(json.loads(bundle(
            "A proof.", [{"lean_name": "DirichletCharacter.LFunctionTrivChar₁_apply_one_ne_zero",
                           "claim": "The value at one is nonzero."}])), "target")
        self.assertIn("LFunctionTrivChar₁_apply_one_ne_zero", document)
        self.assertEqual(facts[0]["lean_name"],
                         "DirichletCharacter.LFunctionTrivChar₁_apply_one_ne_zero")

    def test_updated_compression_prompt_can_resume_reviewed_proof(self):
        old = {"full": "same", "compress": "old"}
        new = {"full": "same", "compress": "new"}
        run = {"prompt_sha256": old.copy(), "full_proof_status": "review_passed",
               "compression_attempts": []}
        self.assertTrue(full.update_resume_prompts(run, new))
        self.assertEqual(run["prompt_sha256"], new)
        self.assertEqual(run["prompt_history"], [old])
        run["compression_attempts"].append({"status": "generating"})
        self.assertFalse(full.update_resume_prompts(run, old))

    def test_updated_full_proof_rules_can_resume_unresolved_run(self):
        old = {"full": "old", "compress": "same"}
        new = {"full": "new", "compress": "same"}
        run = {"prompt_sha256": old.copy(), "full_proof_status": "unresolved",
               "compression_attempts": []}
        self.assertTrue(full.update_resume_prompts(run, new))
        self.assertEqual(run["prompt_sha256"], new)
        self.assertEqual(run["prompt_history"], [old])
        run["compression_attempts"].append({"status": "generating"})
        self.assertFalse(full.update_resume_prompts(run, old))

    def test_short_reviewed_proof_is_reused_without_compression(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_dir = root / "harness/runs/short"
            proof_dir = run_dir / "proof_01"
            proof_dir.mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            proof_path = proof_dir / "full_proof.tex"
            proof_path.write_text(latex("A complete short proof."), encoding="utf-8")
            full_prompt = root / "full.md"
            compress_prompt = root / "compress.md"
            full_prompt.write_text("Full proof instructions", encoding="utf-8")
            compress_prompt.write_text("Compression instructions", encoding="utf-8")
            run_path = run_dir / "run.json"
            record = {
                "schema": "full-proof-first/v1", "target": "target",
                "source_sha256": loop.digest(source.read_bytes()),
                "prompt_sha256": {"full": loop.digest(full_prompt.read_bytes()),
                                  "compress": loop.digest(compress_prompt.read_bytes())},
                "proof_attempts": [{"parent_gap": None,
                                    "status": "full_proof_review_passed",
                                    "full_proof": str(proof_path.relative_to(root)),
                                    "full_proof_sha256": loop.digest(proof_path.read_bytes())}],
                "compression_attempts": [], "full_proof_status": "review_passed",
                "status": "full_proof_review_passed"}
            run_path.write_text(json.dumps(record), encoding="utf-8")
            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(loop, "codex_generate", side_effect=AssertionError("generation called"))):
                full.main(["--source", str(source), "--target", "target",
                           "--resume-run", str(run_path)])
            saved = json.loads(run_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["sketch"], saved["full_proof"])
            self.assertEqual(saved["sketch_status"], "full_proof_reused")
            self.assertEqual(saved["status"], "local_informal_passed")
            self.assertEqual(saved["compression_attempts"], [])

    def test_resume_repairs_previous_failed_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_dir = root / "harness/runs/prior"
            prior_dir = run_dir / "proof_01"
            prior_dir.mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            full_prompt = root / "full.md"
            compress_prompt = root / "compress.md"
            full_prompt.write_text("Full proof instructions", encoding="utf-8")
            compress_prompt.write_text("Compression instructions", encoding="utf-8")
            old_bundle = prior_dir / "full_proof_bundle.json"
            old_bundle.write_text(bundle("Old proof."), encoding="utf-8")
            run_path = run_dir / "run.json"
            run_path.write_text(json.dumps({
                "schema": "full-proof-first/v1", "target": "target",
                "source_sha256": loop.digest(source.read_bytes()),
                "prompt_sha256": {"full": loop.digest(full_prompt.read_bytes()),
                                  "compress": loop.digest(compress_prompt.read_bytes())},
                "proof_attempts": [{"number": 1, "parent_gap": None,
                                    "status": "invalid_full_proof", "issue": "LaTeX compilation failed",
                                    "full_proof_bundle": str(old_bundle.relative_to(root))}],
                "gap_expansions": [], "compression_attempts": [],
                "full_proof_status": "unresolved", "sketch_status": "pending",
                "status": "proof_budget_exhausted"}), encoding="utf-8")
            prompts = []

            def generate(prompt, *_args, **_kwargs):
                prompts.append(prompt)
                return bundle("A corrected proof.")

            def review(*_args, **_kwargs):
                return {"fact_verdicts": [], "gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "Closes.", "full_argument_closes": True,
                        "full_argument": "Closes.", "issues": [],
                        "review_dir": "harness/reviews/mock"}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "compile_sketch")):
                full.main(["--source", str(source), "--target", "target",
                           "--resume-run", str(run_path)])
            self.assertIn("Old proof.", prompts[0])
            self.assertIn("Fix LaTeX syntax first", prompts[0])
            self.assertEqual(json.loads(run_path.read_text())["proof_attempts"][1]["status"],
                             "full_proof_review_passed")

    def test_resume_reaudits_frozen_fact_failure_before_regeneration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_dir = root / "harness/runs/prior"
            prior_dir = run_dir / "proof_01"
            prior_dir.mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            full_prompt = root / "full.md"
            compress_prompt = root / "compress.md"
            full_prompt.write_text("Full proof instructions", encoding="utf-8")
            compress_prompt.write_text("Compression instructions", encoding="utf-8")
            bundle_path = prior_dir / "full_proof_bundle.json"
            bundle_path.write_text(bundle("A complete proof."), encoding="utf-8")
            document, _ = full.render_full_bundle(json.loads(bundle_path.read_text()), "target")
            proof_path = prior_dir / "full_proof.tex"
            proof_path.write_text(document.rstrip() + "\n", encoding="utf-8")
            run_path = run_dir / "run.json"
            run_path.write_text(json.dumps({
                "schema": "full-proof-first/v1", "target": "target",
                "source_sha256": loop.digest(source.read_bytes()),
                "prompt_sha256": {"full": loop.digest(full_prompt.read_bytes()),
                                  "compress": loop.digest(compress_prompt.read_bytes())},
                "proof_attempts": [{"number": 1, "parent_gap": None,
                                    "status": "invalid_full_proof",
                                    "issue": "Allowed facts audit failed: missing context",
                                    "full_proof_bundle": str(bundle_path.relative_to(root)),
                                    "full_proof_bundle_sha256": loop.digest(bundle_path.read_bytes()),
                                    "full_proof": str(proof_path.relative_to(root)),
                                    "full_proof_sha256": loop.digest(proof_path.read_bytes())},
                                   {"number": 2, "parent_gap": None, "status": "generating"}],
                "gap_expansions": [], "compression_attempts": [],
                "full_proof_status": "unresolved", "sketch_status": "pending",
                "status": "proof_budget_exhausted"}), encoding="utf-8")

            def prepare(_facts, _target, audit_dir):
                self.assertEqual(audit_dir.name, "fact_audit_retry_01")
                audit_dir.mkdir()
                return [], ""

            def review(*_args, **_kwargs):
                return {"fact_verdicts": [], "gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "Closes.", "full_argument_closes": True,
                        "full_argument": "Closes.", "issues": [],
                        "review_dir": "harness/reviews/mock"}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(loop, "codex_generate", side_effect=AssertionError("generation called")),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "compile_sketch"),
                  patch.object(full, "prepare_allowed_facts", side_effect=prepare)):
                full.main(["--source", str(source), "--target", "target",
                           "--resume-run", str(run_path), "--proof-only"])
            saved = json.loads(run_path.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["proof_attempts"]), 2)
            self.assertEqual(saved["proof_attempts"][0]["status"], "full_proof_review_passed")
            self.assertEqual(saved["status"], "full_proof_review_passed")

    def test_qualified_written_declaration(self):
        source = ("lemma unrelated : True := trivial\n"
                  "lemma New.zeta_zeros_on_line (h : True) : True := by exact h\n")
        self.assertEqual(full.declaration(source, "New.zeta_zeros_on_line"),
                         "lemma New.zeta_zeros_on_line (h : True) : True")
        self.assertEqual(full.declaration(source, "New.zeta_zeros_on_line", 2),
                         "lemma New.zeta_zeros_on_line (h : True) : True")
        with self.assertRaisesRegex(ValueError, "cannot locate"):
            full.declaration(source, "New.zeta_zeros_on_line", 1)

    def test_written_declaration_with_attributes(self):
        source = ("lemma unrelated : True := trivial\n"
                  "@[fun_prop] lemma analyticAt_entireL s : True := trivial\n"
                  "@[simp]\n@[fun_prop] private theorem attributed : True := trivial\n")
        self.assertEqual(full.declaration(source, "analyticAt_entireL", 2),
                         "@[fun_prop] lemma analyticAt_entireL s : True")
        self.assertEqual(full.declaration(source, "attributed", 4),
                         "@[simp]\n@[fun_prop] private theorem attributed : True")

    def test_full_proof_has_no_word_limit_or_forced_gap(self):
        proof = latex("Proof step. " * 300)
        with patch.object(loop, "word_count", return_value=600):
            self.assertEqual(loop.validate_sketch(proof, Path("full.tex"),
                                                  full_proof=True), ([], 600))
            with self.assertRaisesRegex(ValueError, "limit is 500"):
                loop.validate_sketch(proof, Path("sketch.tex"), allow_no_gaps=True)

    def test_structured_facts_render_claim_on_next_paragraph(self):
        document, facts = full.render_full_bundle(bundle_data := json.loads(bundle(
            "Proof.", [{"lean_name": "Foo.bar", "claim": "The complete claim."}])), "Foo.target")
        self.assertEqual(facts[0]["lean_name"], "Foo.bar")
        self.assertEqual(facts[0]["claim"], "The complete claim.")
        self.assertIn("\\item \\textbf{theorem:} \\texttt{\\detokenize{Foo.bar}}"
                      "\\par\n\nThe complete claim.", document)
        self.assertNotIn(r"\setlength", document)
        with self.assertRaisesRegex(ValueError, "without Allowed facts"):
            full.render_full_bundle({**bundle_data, "proof_tex": latex("Proof.")}, "Foo.target")
        with self.assertRaisesRegex(ValueError, "invalid allowed fact"):
            full.render_full_bundle(json.loads(bundle("Proof.", [
                {"lean_name": "Foo.target", "claim": "The goal."}])), "Foo.target")
        with self.assertRaisesRegex(ValueError, "Lean checks cannot justify"):
            full.render_full_bundle(json.loads(bundle(
                "Proof.\n" + r"\section*{Lean checks}" + "\nThe target compiles.")), "Foo.target")

    def test_full_review_precedes_compression_and_fidelity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            full_prompt = root / "full.md"
            full_prompt.write_text("Full proof instructions", encoding="utf-8")
            compress_prompt = root / "compress.md"
            compress_prompt.write_text("Compress with PATH", encoding="utf-8")
            calls = []

            def generate(_prompt, output, _model, blind=False, source=None, output_schema=None):
                calls.append("full_generation" if "proof_" in output.name else "compression")
                if calls[-1] == "full_generation":
                    self.assertIsNotNone(output_schema)
                    return bundle("The goal follows by the definition of True. " * 100)
                return latex("The goal follows by the definition of True. ",
                             "\\href{run:../proof_01/full_proof.tex}{full proof}")

            def review(_path, _dir, numbers, _goal_file=None, _facts_file=None,
                       _audit_facts_file=None):
                calls.append("full_review")
                self.assertEqual(numbers, [])
                return {"fact_verdicts": [], "gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "The proof closes.",
                        "full_argument_closes": True, "full_argument": "The proof closes.",
                        "issues": [], "review_dir": "harness/reviews/mock"}

            def fidelity(_full_path, _sketch_path, _goal, output, _model):
                calls.append("fidelity_review")
                (output / "answer.json").write_text("{}", encoding="utf-8")
                return {"faithful": True, "all_claims_supported": True,
                        "goal_preserved": True, "issues": []}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(full, "fidelity_review", side_effect=fidelity),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "compile_sketch")):
                full.main(["--source", str(source), "--target", "target"])
            run_path = next((root / "harness/runs").glob("*/run.json"))
            record = json.loads(run_path.read_text(encoding="utf-8"))
            self.assertEqual(calls, ["full_generation", "full_review", "compression",
                                     "fidelity_review"])
            self.assertEqual(record["full_proof_status"], "review_passed")
            self.assertEqual(record["sketch_status"], "faithful_format_passed")
            self.assertEqual(record["status"], "local_informal_passed")
            self.assertEqual(record["proof_attempts"][0]["gap_numbers"], [])
            evidence = root / record["proof_attempts"][0]["lean_check_evidence"]
            self.assertEqual(record["proof_attempts"][0]["lean_check_evidence_sha256"],
                             loop.digest(evidence.read_bytes()))

    def test_unfaithful_compression_does_not_pass_node(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs").mkdir(parents=True)
            source = root / "Target.lean"
            source.write_text("theorem target : True := trivial\n", encoding="utf-8")
            full_prompt = root / "full.md"
            full_prompt.write_text("Full proof", encoding="utf-8")
            compress_prompt = root / "compress.md"
            compress_prompt.write_text("Compress PATH", encoding="utf-8")
            generation_prompts = []

            def generate(_prompt, output, _model, blind=False, source=None, output_schema=None):
                generation_prompts.append(_prompt)
                if "proof_" in output.name:
                    return bundle("The goal follows by the definition of True. " * 100)
                return latex("Unsupported extra assertion. ",
                             "\\href{run:../proof_01/full_proof.tex}{full proof}")

            def review(_path, _dir, _numbers, _goal_file=None, _facts_file=None,
                       _audit_facts_file=None):
                return {"fact_verdicts": [], "gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "Closes.", "full_argument_closes": True,
                        "full_argument": "Closes.", "issues": [],
                        "review_dir": "harness/reviews/mock"}

            def fidelity(_full_path, _sketch_path, _goal, output, _model):
                (output / "answer.json").write_text("{}", encoding="utf-8")
                return {"faithful": False, "all_claims_supported": False,
                        "goal_preserved": True, "issues": ["unsupported extra assertion"],
                        "repair_suggestions": ["Remove the extra assertion from the sketch."]}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(full, "fidelity_review", side_effect=fidelity),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "compile_sketch")):
                full.main(["--source", str(source), "--target", "target",
                           "--max-compression-rounds", "2"])
            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["full_proof_status"], "review_passed")
            self.assertEqual(record["sketch_status"], "unresolved")
            self.assertEqual(record["status"], "compression_budget_exhausted")
            self.assertEqual(record["unresolved_obligations"],
                             ["unsupported extra assertion"] * 2)
            self.assertEqual(record["repair_suggestions"],
                             ["Remove the extra assertion from the sketch."] * 2)
            self.assertIn("Remove the extra assertion from the sketch.",
                          generation_prompts[2])


if __name__ == "__main__":
    unittest.main()
