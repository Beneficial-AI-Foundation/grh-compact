"""Check the full-proof gate and compression gate without model calls."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import full_proof_first as full
from harness import run_sketch_loop as loop


def latex(main: str, link: str = "") -> str:
    return ("\\documentclass{article}\n\\usepackage{hyperref}\n"
            "\\begin{document}\n\\section*{Main line}\n" + main + link +
            "\n\\section*{Allowed facts}\n\\end{document}\n")


class FullProofFirstTest(unittest.TestCase):
    def test_qualified_written_declaration(self):
        source = ("lemma unrelated : True := trivial\n"
                  "lemma New.zeta_zeros_on_line (h : True) : True := by exact h\n")
        self.assertEqual(full.declaration(source, "New.zeta_zeros_on_line"),
                         "lemma New.zeta_zeros_on_line (h : True) : True")
        self.assertEqual(full.declaration(source, "New.zeta_zeros_on_line", 2),
                         "lemma New.zeta_zeros_on_line (h : True) : True")
        with self.assertRaisesRegex(ValueError, "cannot locate"):
            full.declaration(source, "New.zeta_zeros_on_line", 1)

    def test_full_proof_has_no_word_limit_or_forced_gap(self):
        proof = latex("Proof step. " * 300)
        with patch.object(loop, "word_count", return_value=600):
            self.assertEqual(loop.validate_sketch(proof, Path("full.tex"),
                                                  full_proof=True), ([], 600))
            with self.assertRaisesRegex(ValueError, "limit is 500"):
                loop.validate_sketch(proof, Path("sketch.tex"), allow_no_gaps=True)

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

            def generate(_prompt, output, _model, blind=False, source=None):
                calls.append("full_generation" if "proof_" in output.name else "compression")
                if calls[-1] == "full_generation":
                    return latex("The goal follows by the definition of True. " * 100)
                return latex("The goal follows by the definition of True. ",
                             "\\href{run:../proof_01/full_proof.tex}{full proof}")

            def review(_path, _dir, numbers, _goal_file=None, _facts_file=None):
                calls.append("full_review")
                self.assertEqual(numbers, [])
                return {"gap_reviews": [], "conditional_argument_closes": True,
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
                  patch.object(loop, "compile_sketch"),
                  patch.object(full, "audit_allowed_facts", return_value=(True, [], ""))):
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

            def generate(_prompt, output, _model, blind=False, source=None):
                if "proof_" in output.name:
                    return latex("The goal follows by the definition of True.")
                return latex("Unsupported extra assertion. ",
                             "\\href{run:../proof_01/full_proof.tex}{full proof}")

            def review(_path, _dir, _numbers, _goal_file=None, _facts_file=None):
                return {"gap_reviews": [], "conditional_argument_closes": True,
                        "conditional_argument": "Closes.", "full_argument_closes": True,
                        "full_argument": "Closes.", "issues": [],
                        "review_dir": "harness/reviews/mock"}

            def fidelity(_full_path, _sketch_path, _goal, output, _model):
                (output / "answer.json").write_text("{}", encoding="utf-8")
                return {"faithful": False, "all_claims_supported": False,
                        "goal_preserved": True, "issues": ["unsupported extra assertion"]}

            with (patch.object(full, "ROOT", root), patch.object(loop, "ROOT", root),
                  patch.object(full, "FULL_PROMPT", full_prompt),
                  patch.object(full, "COMPRESS_PROMPT", compress_prompt),
                  patch.object(full, "fidelity_review", side_effect=fidelity),
                  patch.object(loop, "codex_generate", side_effect=generate),
                  patch.object(loop, "review_sketch", side_effect=review),
                  patch.object(loop, "compile_sketch"),
                  patch.object(full, "audit_allowed_facts", return_value=(True, [], ""))):
                full.main(["--source", str(source), "--target", "target",
                           "--max-compression-rounds", "1"])
            record = json.loads(next((root / "harness/runs").glob("*/run.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["full_proof_status"], "review_passed")
            self.assertEqual(record["sketch_status"], "unresolved")
            self.assertEqual(record["status"], "compression_budget_exhausted")
            self.assertEqual(record["unresolved_obligations"],
                             ["unsupported extra assertion"])


if __name__ == "__main__":
    unittest.main()
