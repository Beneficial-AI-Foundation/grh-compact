"""Check that allowed facts cannot silently become discharged obligations."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.allowed_facts import inventory
from harness import run_rh_sketch_tree as tree


def sketch(body: str) -> str:
    return "\\section*{Allowed facts}\n\\begin{itemize}\n" + body + "\n\\end{itemize}\n\\end{document}"


class AllowedFactsTest(unittest.TestCase):
    def test_theorem_is_pending_and_self_reference_is_rejected(self):
        facts = inventory(sketch(r"\item[theorem: \texttt{\detokenize{Foo.bar_baz}}] A precise claim."), "Foo.target")
        self.assertEqual(facts[0]["audit_status"], "pending")
        self.assertEqual(facts[0]["lean_name"], "Foo.bar_baz")
        with self.assertRaisesRegex(ValueError, "own Allowed fact"):
            inventory(sketch(r"\item[theorem: Foo.target] The goal."), "Foo.target")

    def test_claim_after_theorem_line_is_parsed(self):
        body = ("\\item \\textbf{theorem:} \\texttt{\\detokenize{Foo.bar_baz}}"
                "\\par\n\nA precise claim.")
        facts = inventory(sketch(body), "Foo.target")
        self.assertEqual(facts[0]["claim"], "A precise claim.")

    def test_free_prose_remains_unresolved(self):
        facts = inventory(sketch("Assume a difficult theorem."), "Foo.target")
        self.assertEqual([fact["audit_status"] for fact in facts], ["pending"])

    def test_background_claim_must_be_a_gap(self):
        with self.assertRaisesRegex(ValueError, "prove claims as numbered gaps"):
            inventory(sketch(r"\item[background: basic] Elementary arithmetic."), "Foo.target")

    def test_no_named_prerequisites_is_allowed(self):
        self.assertEqual(inventory(sketch(""), "Foo.target"), [])
        self.assertEqual(inventory("\\section*{Allowed facts}\n\\end{document}",
                                   "Foo.target"), [])

    def test_project_theorem_binds_to_one_declaration_and_queues_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Upstream.lean").write_text("theorem bar : True := trivial\n", encoding="utf-8")
            index = {"bar": [{"name": "Foo.bar", "source": "Upstream.lean", "line": 1}]}
            with patch.object(tree, "ROOT", root):
                facts, dependencies = tree.resolve_allowed_facts(
                    inventory(sketch(r"\item[theorem: Foo.bar] True."), "Foo.target"),
                    index, "Foo.target")
            self.assertEqual(facts[0]["audit_status"], "pending_dependency")
            self.assertEqual(dependencies[0]["name"], "Foo.bar")
            self.assertEqual(len(facts[0]["source_sha256"]), 64)

    def test_unmatched_theorem_stays_unresolved(self):
        facts, dependencies = tree.resolve_allowed_facts(
            inventory(sketch(r"\item[theorem: Foo.missing] A claim."), "Foo.target"),
            {}, "Foo.target")
        self.assertEqual(facts[0]["audit_status"], "unresolved_declaration")
        self.assertEqual(dependencies, [])

    def test_mathlib_theorem_is_bound_without_project_dependency(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".lake/packages/mathlib/Mathlib/Example.lean"
            source.parent.mkdir(parents=True)
            source.write_text("namespace MeasureTheory\nnamespace Integrable\n"
                              "theorem enorm_toL1 : True := trivial\n"
                              "end Integrable\nend MeasureTheory\n", encoding="utf-8")
            with patch.object(tree, "ROOT", root):
                facts, dependencies = tree.resolve_allowed_facts(
                    inventory(sketch(r"\item[theorem: MeasureTheory.Integrable.enorm_toL1] True."),
                              "Foo.target"), {}, "Foo.target")
            self.assertEqual(facts[0]["audit_status"], "trusted_library")
            self.assertEqual(facts[0]["lean_declaration"], "theorem enorm_toL1 : True")
            self.assertEqual(dependencies, [])

    def test_unqualified_mathlib_theorem_uses_global_name(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".lake/packages/mathlib/Mathlib/Example.lean"
            source.parent.mkdir(parents=True)
            source.write_text("section Monoid\nvariable {M : Type*} [Monoid M]\n"
                              "theorem one_mul : True := trivial\nend Monoid\n"
                              "namespace Other\ntheorem one_mul : True := trivial\nend Other\n",
                              encoding="utf-8")
            with patch.object(tree, "ROOT", root):
                facts, dependencies = tree.resolve_allowed_facts(
                    inventory(sketch(r"\item[theorem: one_mul] True."), "Foo.target"),
                    {}, "Foo.target")
            self.assertEqual(facts[0]["audit_status"], "trusted_library")
            self.assertEqual(facts[0]["line"], 3)
            self.assertEqual(facts[0]["scope_variables"], "variable {M : Type*} [Monoid M]")
            self.assertEqual(dependencies, [])


if __name__ == "__main__":
    unittest.main()
