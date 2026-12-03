"""Exercise the pre-review fact gate without calling Codex."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import fact_audit


class FactAuditTest(unittest.TestCase):
    def test_empty_allowed_facts_pass_without_model_call(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(fact_audit.subprocess, "run") as run:
                passed, facts, reason = fact_audit.audit([], "target", Path(directory) / "audit")
            self.assertTrue(passed)
            self.assertEqual(facts, [])
            self.assertEqual(reason, "")
            run.assert_not_called()

    def test_background_claim_is_reviewed_too(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def run(command, **_kwargs):
                answer = Path(command[command.index("--output-last-message") + 1])
                answer.write_text(json.dumps({"facts": [{"lean_name": "background:basic",
                    "status": "mismatch", "reason": "This is a substantive theorem."}]}),
                    encoding="utf-8")
                return subprocess.CompletedProcess(command, 0, '{"type":"turn.completed"}\n', "")

            with patch.object(fact_audit.subprocess, "run", side_effect=run):
                passed, facts, _ = fact_audit.audit(
                    [{"kind": "background", "lean_name": None,
                      "claim": "Every character has property P.",
                      "audit_status": "trusted_background"}], "target", root / "audit")
            self.assertFalse(passed)
            self.assertEqual(facts[0]["audit_status"], "claim_mismatch")

    def test_mismatch_blocks_and_entailed_claim_preserves_dependency(self):
        for verdict, expected in (("mismatch", False), ("entailed", True)):
            with self.subTest(verdict=verdict), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "Upstream.lean").write_text(
                    "theorem upstream (h : P) : Q := by\n  sorry\n", encoding="utf-8")
                fact = {"kind": "theorem", "lean_name": "upstream",
                        "claim": "If P, then Q" if verdict == "entailed" else "Q",
                        "audit_status": "pending"}
                index = {"upstream": [{"name": "upstream", "source": "Upstream.lean", "line": 1}]}

                def run(command, **kwargs):
                    self.assertEqual(command[command.index("--cd") + 1], kwargs["cwd"])
                    self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
                    self.assertIn(f"repository at {root}", kwargs["input"])
                    self.assertIn('"source": "Upstream.lean"', kwargs["input"])
                    self.assertIn("inspect the declaration, active scope", kwargs["input"])
                    answer = Path(command[command.index("--output-last-message") + 1])
                    answer.write_text(json.dumps({"facts": [{"lean_name": "upstream",
                        "status": verdict, "reason": "The condition P is required."}]}), encoding="utf-8")
                    events = ('{"type":"item.completed","item":{"type":"command_execution"}}\n'
                              '{"type":"turn.completed"}\n')
                    return subprocess.CompletedProcess(command, 0, events, "")

                with (patch.object(fact_audit, "ROOT", root),
                      patch.object(fact_audit.tree, "ROOT", root),
                      patch.object(fact_audit.tree, "declaration_index", return_value=index),
                      patch.object(fact_audit.subprocess, "run", side_effect=run)):
                    passed, facts, _ = fact_audit.audit([fact], "target", root / "audit")
                self.assertEqual(passed, expected)
                self.assertEqual(facts[0]["audit_status"],
                                 "pending_dependency" if expected else "claim_mismatch")
                self.assertEqual(facts[0]["claim_match_status"],
                                 "informally_entailed" if expected else "mismatch")

    def test_unresolved_fact_never_reaches_reviewer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (patch.object(fact_audit.tree, "declaration_index", return_value={}),
                  patch.object(fact_audit.tree, "mathlib_declaration", return_value=None)):
                with patch.object(fact_audit.subprocess, "run") as run:
                    passed, _, reason = fact_audit.audit(
                        [{"kind": "theorem", "lean_name": "missing", "claim": "A",
                          "audit_status": "pending"}], "target", root / "audit")
            self.assertFalse(passed)
            self.assertIn("missing", reason)
            run.assert_not_called()

    def test_entailed_mathlib_fact_keeps_library_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".lake/packages/mathlib/Mathlib/Example.lean"
            source.parent.mkdir(parents=True)
            source.write_text("namespace Foo\ntheorem bar : True := trivial\nend Foo\n",
                              encoding="utf-8")

            def run(command, **_kwargs):
                answer = Path(command[command.index("--output-last-message") + 1])
                answer.write_text(json.dumps({"facts": [{"lean_name": "Foo.bar",
                    "status": "entailed", "reason": "The declaration states True."}]}),
                    encoding="utf-8")
                return subprocess.CompletedProcess(command, 0, '{"type":"turn.completed"}\n', "")

            with (patch.object(fact_audit.tree, "ROOT", root),
                  patch.object(fact_audit.tree, "declaration_index", return_value={}),
                  patch.object(fact_audit.tree, "mathlib_declaration", return_value={
                      "name": "Foo.bar", "source": ".lake/packages/mathlib/Mathlib/Example.lean",
                      "line": 2}),
                  patch.object(fact_audit.subprocess, "run", side_effect=run)):
                passed, facts, _ = fact_audit.audit(
                    [{"kind": "theorem", "lean_name": "Foo.bar", "claim": "True",
                      "audit_status": "pending"}], "Foo.target", root / "audit")
            self.assertTrue(passed)
            self.assertEqual(facts[0]["audit_status"], "trusted_library")


if __name__ == "__main__":
    unittest.main()
