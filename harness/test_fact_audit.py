"""Exercise the pre-review fact gate without calling Codex."""

import json
import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import fact_audit


class FactAuditTest(unittest.TestCase):
    @staticmethod
    def verdict(name, status, reason, source=None, line=None):
        return {"lean_name": name, "status": status, "reason": reason,
                "source": str(source) if source is not None else None, "line": line}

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
                answer.write_text(json.dumps({"facts": [self.verdict(
                    "background:basic", "mismatch", "This is a substantive theorem.")]}),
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
                (root / "src").mkdir()
                (root / "src/Upstream.lean").write_text(
                    "theorem upstream (h : P) : Q := by\n  sorry\n", encoding="utf-8")
                fact = {"kind": "theorem", "lean_name": "upstream",
                        "claim": "If P, then Q" if verdict == "entailed" else "Q",
                        "audit_status": "pending"}
                index = {"upstream": [{"name": "upstream", "source": "src/Upstream.lean", "line": 1}]}

                def run(command, **kwargs):
                    self.assertEqual(command[command.index("--cd") + 1], kwargs["cwd"])
                    self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
                    self.assertIn(f"repository at {root}", kwargs["input"])
                    self.assertIn('"source": "src/Upstream.lean"', kwargs["input"])
                    self.assertIn("inspect the declaration, active scope", kwargs["input"])
                    self.assertIn("must receive status entailed even though its proof "
                                  "remains a pending dependency", kwargs["input"])
                    self.assertIn("the program records that dependency separately",
                                  kwargs["input"])
                    self.assertIn("The program computes the source SHA-256", kwargs["input"])
                    answer = Path(command[command.index("--output-last-message") + 1])
                    location = self.verdict("upstream", verdict, "The condition P is required.",
                                            root / "src/Upstream.lean", 1)
                    location["source"] = "src/Upstream.lean"
                    answer.write_text(json.dumps({"facts": [location]}), encoding="utf-8")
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
                if expected:
                    self.assertEqual(facts[0]["source_sha256"],
                                     hashlib.sha256((root / "src/Upstream.lean").read_bytes()).hexdigest())

    def test_unresolved_fact_reaches_reviewer_and_stays_unresolved_without_location(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (patch.object(fact_audit.tree, "declaration_index", return_value={}),
                  patch.object(fact_audit.tree, "mathlib_declaration", return_value=None),
                  patch.object(fact_audit, "find_named_instance", return_value=None)):
                def run(command, **_kwargs):
                    answer = Path(command[command.index("--output-last-message") + 1])
                    answer.write_text(json.dumps({"facts": [self.verdict(
                        "missing", "uncertain", "No declaration found.")]}), encoding="utf-8")
                    return subprocess.CompletedProcess(command, 0, '{"type":"turn.completed"}\n', "")
                with patch.object(fact_audit.subprocess, "run", side_effect=run) as call:
                    passed, _, reason = fact_audit.audit(
                        [{"kind": "theorem", "lean_name": "missing", "claim": "A",
                          "audit_status": "pending"}], "target", root / "audit")
            self.assertFalse(passed)
            self.assertIn("missing", reason)
            call.assert_called_once()

    def test_ai_located_fact_requires_matching_source_and_line(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".lake/packages/mathlib/Mathlib/Example.lean"
            source.parent.mkdir(parents=True)
            source.write_text("namespace Foo\ntheorem bar : True := trivial\nend Foo\n",
                              encoding="utf-8")
            for line, expected in ((2, True), (1, False)):
                with self.subTest(line=line):
                    def run(command, **_kwargs):
                        answer = Path(command[command.index("--output-last-message") + 1])
                        location = self.verdict("Foo.bar", "entailed", "Theorem says True.",
                                                source, line)
                        location["source"] = source.relative_to(root).as_posix()
                        answer.write_text(json.dumps({"facts": [location]}), encoding="utf-8")
                        return subprocess.CompletedProcess(command, 0,
                                                           '{"type":"turn.completed"}\n', "")
                    with (patch.object(fact_audit, "ROOT", root),
                          patch.object(fact_audit.tree, "ROOT", root),
                          patch.object(fact_audit.tree, "declaration_index", return_value={}),
                          patch.object(fact_audit.tree, "mathlib_declaration", return_value=None),
                          patch.object(fact_audit, "find_named_instance", return_value=None),
                          patch.object(fact_audit.subprocess, "run", side_effect=run)):
                        passed, facts, _ = fact_audit.audit(
                            [{"kind": "theorem", "lean_name": "Foo.bar", "claim": "True",
                              "audit_status": "pending"}], "Foo.target", root / f"audit_{line}")
                    self.assertEqual(passed, expected)
                    self.assertEqual(facts[0]["audit_status"],
                                     "trusted_library" if expected else "insufficient_evidence")

    def test_named_instance_location_and_type_are_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/Example.lean"
            source.parent.mkdir()
            source.write_text(
                "namespace Data\ninstance (priority := 100) hasBound (n : Nat) : Bound n where\n"
                "  lower := trivial\ninstance Bound (Nat.succ 0) := by infer_instance\nend Data\n",
                encoding="utf-8")
            with (patch.object(fact_audit, "ROOT", root),
                  patch.object(fact_audit.tree, "ROOT", root)):
                location = fact_audit.find_named_instance("Data.hasBound")
                self.assertEqual(location["line"], 2)
                self.assertTrue(location["lean_declaration"].endswith(": Bound n"))
                self.assertEqual(location["audit_status"], "pending_dependency")
                location, _ = fact_audit.verify_location("Data.Bound", "src/Example.lean", 4)
                self.assertIsNone(location)
                facts = [{"kind": "theorem", "lean_name": "Data.hasBound"}]
                passed, _, _ = fact_audit.apply_verdicts(facts, [
                    self.verdict("Data.hasBound", "entailed", "The instance gives a bound.",
                                 "src/Example.lean", 2)], root)
                self.assertTrue(passed)
                passed, facts, _ = fact_audit.apply_verdicts(facts, [
                    self.verdict("Data.hasBound", "entailed", "Wrong citation.",
                                 "src/Example.lean", 3)], root)
                self.assertFalse(passed)
                self.assertIn("location_error", facts[0])

    def test_ai_location_rejects_path_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/Example.lean"
            source.parent.mkdir()
            source.write_text("theorem bar : True := trivial\n", encoding="utf-8")
            with (patch.object(fact_audit, "ROOT", root),
                  patch.object(fact_audit.tree, "ROOT", root)):
                location, error = fact_audit.verify_location("bar", "src/Example.lean", 1)
                _, path_error = fact_audit.verify_location("bar", "../Example.lean", 1)
            self.assertEqual(error, "")
            self.assertEqual(location["source_sha256"],
                             hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertIn("outside", path_error)

    def test_entailed_mathlib_fact_keeps_library_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".lake/packages/mathlib/Mathlib/Example.lean"
            source.parent.mkdir(parents=True)
            source.write_text("namespace Foo\ntheorem bar : True := trivial\nend Foo\n",
                              encoding="utf-8")

            def run(command, **_kwargs):
                answer = Path(command[command.index("--output-last-message") + 1])
                location = self.verdict("Foo.bar", "entailed", "The declaration states True.",
                                        source, 2)
                location["source"] = source.relative_to(root).as_posix()
                answer.write_text(json.dumps({"facts": [location]}),
                    encoding="utf-8")
                return subprocess.CompletedProcess(command, 0, '{"type":"turn.completed"}\n', "")

            with (patch.object(fact_audit, "ROOT", root),
                  patch.object(fact_audit.tree, "ROOT", root),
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
