"""Check that the RH tree processes upstream theorems."""

import json
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from harness import run_rh_sketch_tree as tree
from harness import link_sketches
from harness.allowed_facts import inventory


class RhSketchTreeTest(unittest.TestCase):
    def test_project_fact_carries_active_section_variables(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src/Example.lean"
            source.parent.mkdir()
            source.write_text("section\nvariable (n : Nat)\nlemma helper : n = n := rfl\nend\n",
                              encoding="utf-8")
            fact = {"kind": "theorem", "lean_name": "helper", "claim": "n = n"}
            index = {"helper": [{"name": "helper", "source": "src/Example.lean", "line": 3}]}
            with patch.object(tree, "ROOT", root):
                bound, _ = tree.resolve_allowed_facts([fact], index, "target")
            self.assertIn("variable (n : Nat)", bound[0]["scope_variables"])

    def test_old_tree_source_prefix_is_resolved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "src").mkdir()
            (root / "src/Main.lean").write_text("theorem riemannHypothesis : True := trivial\n",
                                                   encoding="utf-8")
            with patch.object(tree, "ROOT", root):
                node = tree.normalize_saved_node({"name": "riemannHypothesis",
                    "source": "grh-compact/src/Main.lean",
                    "dependencies": [{"name": "other", "source": "grh-compact/src/Main.lean"}]})
            self.assertEqual(node["source"], "src/Main.lean")
            self.assertEqual(node["dependencies"][0]["source"], "src/Main.lean")

    def test_tree_error_preserves_pending_node_and_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness").mkdir()
            top = {"name": "riemannHypothesis", "source": "src/Main.lean", "line": 1}
            with (patch.object(tree, "ROOT", root),
                  patch.object(tree, "declaration_index", return_value={}),
                  patch.object(tree, "find_root", return_value=top),
                  patch.object(tree, "project_dependencies", side_effect=FileNotFoundError("missing")),
                  patch.object(tree, "run_local") as run):
                tree.main([])
            record = json.loads(next((root / "harness/rh_trees").glob("*/tree.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "error")
            self.assertEqual(record["frontier"], [top])
            run.assert_not_called()

    def test_resume_tree_retries_unfinished_node_then_frontier(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tree_path = root / "harness/rh_trees/prior/tree.json"
            tree_path.parent.mkdir(parents=True)
            (root / "src").mkdir()
            (root / "src/Upstream.lean").write_text(
                "theorem Upstream : True := trivial\n", encoding="utf-8")
            unfinished = {"name": "riemannHypothesis", "source": "src/Main.lean",
                          "line": 1, "local_status": "round_limit_reached",
                          "local_run": "harness/runs/prior/run.json", "dependencies": []}
            frontier = {"name": "Upstream", "source": "src/Upstream.lean"}
            tree_path.write_text(json.dumps({
                "schema": "rh-sketch-tree/v2", "root": "riemannHypothesis",
                "nodes": [unfinished], "frontier": [frontier],
                "status": "node_limit_reached"}), encoding="utf-8")
            calls = []

            def local(node, args):
                calls.append((node["name"], args.resume_run))
                return "local_informal_passed", "harness/runs/new/run.json"

            with (patch.object(tree, "ROOT", root),
                  patch.object(tree, "declaration_index", return_value={
                      "Upstream": [{"name": "Upstream", "source": "src/Upstream.lean",
                                    "line": 1}]}),
                  patch.object(tree, "find_root", return_value=unfinished),
                  patch.object(tree, "project_dependencies", return_value=([], [])),
                  patch.object(tree, "run_local", side_effect=local)):
                tree.main(["--resume-tree", str(tree_path)])
            saved = json.loads(tree_path.read_text(encoding="utf-8"))
            self.assertEqual([name for name, _ in calls],
                             ["riemannHypothesis", "Upstream"])
            self.assertEqual([n["name"] for n in saved["nodes"]],
                             ["riemannHypothesis", "Upstream"])
            self.assertEqual(saved["frontier"], [])

    def test_compact_project_source_tree_is_indexed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "grh-compact/src"
            source.mkdir(parents=True)
            (source / "Main.lean").write_text(
                "theorem riemannHypothesis : True := helper\n", encoding="utf-8")
            (source / "Helper.lean").write_text(
                "theorem helper : True := trivial\n", encoding="utf-8")
            with patch.object(tree, "ROOT", root):
                index = tree.declaration_index()
                self.assertEqual(tree.find_root(index)["source"],
                                 "grh-compact/src/Main.lean")
                self.assertEqual(index["helper"][0]["source"],
                                 "grh-compact/src/Helper.lean")

    def test_attributed_declaration_and_commented_namespace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "src"
            source.mkdir()
            (source / "Main.lean").write_text(
                "/-! A namespace bogus mentioned in prose. -/\n"
                "namespace Actual\n@[simp] theorem named₁ : True := trivial\nend Actual\n",
                encoding="utf-8")
            with patch.object(tree, "ROOT", root):
                tree.namespace_at.cache_clear()
                index = tree.declaration_index()
                self.assertEqual(tree.qualified(index["named₁"][0])["name"], "Actual.named₁")
                tree.namespace_at.cache_clear()

    def test_mathlib_fully_qualified_and_root_declarations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".lake/packages/mathlib/Mathlib/Demo.lean"
            source.parent.mkdir(parents=True)
            source.write_text(
                "/-! A namespace Bogus in prose. -/\n"
                "@[simp] theorem Fintype.card_fin : True := trivial\n"
                "lemma _root_.IsCompact.reProdIm : True := trivial\n",
                encoding="utf-8")
            with patch.object(tree, "ROOT", root):
                self.assertEqual(tree.mathlib_declaration("Fintype.card_fin")["line"], 2)
                self.assertEqual(tree.mathlib_declaration("IsCompact.reProdIm")["line"], 3)

    def test_mathlib_dotted_declaration_inside_namespace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / ".lake/packages/mathlib/Mathlib/Demo.lean"
            source.parent.mkdir(parents=True)
            source.write_text("namespace IntermediateField\n"
                              "theorem adjoin.finrank : True := trivial\n"
                              "end IntermediateField\n", encoding="utf-8")
            with patch.object(tree, "ROOT", root):
                self.assertEqual(tree.mathlib_declaration(
                    "IntermediateField.adjoin.finrank")["line"], 2)

    def test_allowed_fact_links_to_generated_child_and_remains_parseable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent_dir = root / "harness/runs/parent/round_01"
            child_dir = root / "harness/runs/child/round_01"
            parent_dir.mkdir(parents=True)
            child_dir.mkdir(parents=True)
            source = (r"\documentclass{article}" + "\n" + r"\begin{document}" + "\n"
                      + r"\section*{Allowed facts}" + "\n"
                      + r"\item[theorem: \texttt{\detokenize{Child.fact}}] The fact." + "\n"
                      + r"\item[theorem: Missing.fact] Unresolved." + "\n"
                      + r"\end{document}" + "\n")
            (parent_dir / "generator_answer.tex").write_text(source, encoding="utf-8")
            parent = parent_dir / "parent_round_01.tex"
            parent.write_text(source, encoding="utf-8")
            child = child_dir / "child_round_01.tex"
            child.write_text(source, encoding="utf-8")
            for name in ("parent", "child"):
                run_dir = root / f"harness/runs/{name}"
                (run_dir / "run.json").write_text(json.dumps({"rounds": [{"number": 1,
                    "parent_gap": None}]}), encoding="utf-8")
            tree_path = root / "tree.json"
            tree_path.write_text(json.dumps({"nodes": [
                {"name": "Parent", "local_run": "harness/runs/parent/run.json"},
                {"name": "Child.fact", "local_run": "harness/runs/child/run.json"}]}),
                encoding="utf-8")
            with patch.object(link_sketches, "compile_sketch") as compile_pdf:
                links = link_sketches.link_tree(tree_path, root)
                link_sketches.link_tree(tree_path, root)
            linked = parent.read_text(encoding="utf-8")
            self.assertEqual(links[str(parent.relative_to(root))], ["Child.fact"])
            self.assertIn(r"\usepackage{hyperref}", linked)
            self.assertIn(r"\href{run:../../child/round_01/child_round_01.tex}", linked)
            self.assertEqual(linked.count("[open LaTeX sketch]"), 1)
            self.assertIn(r"\item[theorem: Missing.fact] Unresolved.", linked)
            self.assertEqual([fact.get("lean_name") for fact in inventory(linked, "Parent")],
                             ["Child.fact", "Missing.fact"])
            self.assertEqual(compile_pdf.call_count, 1)

    def test_local_round_progress_is_forwarded(self):
        class Process:
            def __init__(self, root):
                self.stdout = io.StringIO(
                    "[Target 第 1/2 轮] 开始：生成定理草图\n"
                    "[Target 第 1/2 轮] 结束：passed\n"
                    f"Already passed: {root}/harness/runs/prior/run.json\n")

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def wait(self):
                return 0

        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            with (patch.object(tree, "ROOT", Path(directory)),
                  patch.object(tree.subprocess, "Popen", return_value=Process(directory))):
                with redirect_stdout(output):
                    status, path = tree.run_local({"source": "src/Main.lean", "name": "Target"},
                                                  type("Args", (), {"max_rounds": 2,
                                                                     "max_depth": 4, "force": False,
                                                                     "model": None,
                                                                     "overall_model": None})())
        self.assertEqual(status, "local_informal_passed")
        self.assertEqual(path, "harness/runs/prior/run.json")
        self.assertIn("开始：生成定理草图", output.getvalue())
        self.assertIn("结束：passed", output.getvalue())

    def test_resumed_local_budget_is_additional(self):
        class Process:
            def __init__(self, prior):
                self.stdout = io.StringIO(f"Already passed: {prior}\n")

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def wait(self):
                return 0

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prior = root / "prior/run.json"
            prior.parent.mkdir()
            prior.write_text(json.dumps({"rounds": [{}, {}]}), encoding="utf-8")
            args = type("Args", (), {"max_rounds": 3, "max_depth": 4, "force": False,
                                     "model": None, "overall_model": None,
                                     "resume_run": prior})()
            with (patch.object(tree, "ROOT", root),
                  patch.object(tree.subprocess, "Popen", return_value=Process(prior)) as popen):
                tree.run_local({"source": "src/Main.lean", "name": "Target"}, args)
            command = popen.call_args.args[0]
            self.assertEqual(command[command.index("--max-rounds") + 1], "5")
            self.assertEqual(command[command.index("--resume-run") + 1], str(prior))

    def test_qualified_reference_and_unqualified_root_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "src").mkdir()
            (root / "src/Main.lean").write_text(
                "theorem riemannHypothesis : True := rhOfAll\n", encoding="utf-8")
            (root / "src/Upstream.lean").write_text(
                "namespace Foo\n"
                "theorem bar : True := trivial\n"
                "end Foo\n"
                "theorem rhOfAll : True := Foo.bar\n", encoding="utf-8")
            index = {"riemannHypothesis": [{"name": "riemannHypothesis",
                     "source": "src/Main.lean", "line": 1}],
                     "rhOfAll": [{"name": "rhOfAll", "source": "src/Upstream.lean", "line": 4}],
                     "bar": [{"name": "bar", "source": "src/Upstream.lean", "line": 2}]}
            with patch.object(tree, "ROOT", root):
                tree.namespace_at.cache_clear()
                deps, ambiguous = tree.project_dependencies(index["riemannHypothesis"][0], index)
                self.assertEqual([item["name"] for item in deps], ["rhOfAll"])
                deps, ambiguous = tree.project_dependencies(index["rhOfAll"][0], index)
                self.assertEqual([item["name"] for item in deps], ["Foo.bar"])
                self.assertEqual(ambiguous, [])

    def test_local_pass_continues_to_upstream_theorem(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness").mkdir()
            top = {"name": "riemannHypothesis", "source": "src/Main.lean", "line": 1}
            upstream = {"name": "rhOfAll", "source": "src/Upstream.lean", "line": 1}

            def dependencies(node, _index):
                return ([upstream], []) if node["name"] == "riemannHypothesis" else ([], [])

            with (patch.object(tree, "ROOT", root),
                  patch.object(tree, "declaration_index", return_value={}),
                  patch.object(tree, "find_root", return_value=top),
                  patch.object(tree, "project_dependencies", side_effect=dependencies),
                  patch.object(tree, "run_local", return_value=("local_informal_passed", "local/run.json"))):
                tree.main([])
            record = json.loads(next((root / "harness/rh_trees").glob("*/tree.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "source_scan_exhausted")
            self.assertEqual(record["frontier"], [])
            self.assertEqual([node["name"] for node in record["nodes"]],
                             ["riemannHypothesis", "rhOfAll"])
            self.assertTrue(all(node["local_status"] == "local_informal_passed" for node in record["nodes"]))
            self.assertEqual(record["word_limit_per_node"], 500)

    def test_max_nodes_stops_tree_and_preserves_frontier(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness").mkdir()
            top = {"name": "riemannHypothesis", "source": "src/Main.lean", "line": 1}
            upstream = {"name": "rhOfAll", "source": "src/Upstream.lean", "line": 1}

            with (patch.object(tree, "ROOT", root),
                  patch.object(tree, "declaration_index", return_value={}),
                  patch.object(tree, "find_root", return_value=top),
                  patch.object(tree, "project_dependencies", return_value=([upstream], [])),
                  patch.object(tree, "run_local", return_value=("local_informal_passed", "local/run.json")) as run):
                tree.main(["--max-nodes", "1", "--max-rounds", "10"])

            record = json.loads(next((root / "harness/rh_trees").glob("*/tree.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["max_nodes"], 1)
            self.assertEqual(record["status"], "node_limit_reached")
            self.assertEqual([node["name"] for node in record["nodes"]], ["riemannHypothesis"])
            self.assertEqual(record["frontier"], [{"name": "rhOfAll", "source": "src/Upstream.lean"}])
            self.assertEqual(run.call_count, 1)

    def test_allowed_theorem_adds_dependency_and_keeps_root_conditional(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs/local").mkdir(parents=True)
            (root / "src").mkdir()
            (root / "src/Upstream.lean").write_text(
                "theorem upstream : True := trivial\n", encoding="utf-8")
            local = root / "harness/runs/local/run.json"
            local.write_text(json.dumps({"rounds": [{"parent_gap": None,
                "status": "local_informal_passed", "allowed_facts": [{
                    "kind": "theorem", "lean_name": "upstream", "claim": "True",
                    "audit_status": "pending"}]}]}), encoding="utf-8")
            top = {"name": "riemannHypothesis", "source": "src/Main.lean", "line": 1}
            upstream = {"name": "upstream", "source": "src/Upstream.lean", "line": 1}
            with (patch.object(tree, "ROOT", root),
                  patch.object(tree, "declaration_index", return_value={"upstream": [upstream]}),
                  patch.object(tree, "find_root", return_value=top),
                  patch.object(tree, "project_dependencies", return_value=([], [])),
                  patch.object(tree, "run_local", return_value=(
                      "local_informal_passed", "harness/runs/local/run.json"))):
                tree.main(["--max-nodes", "1"])
            record = json.loads(next((root / "harness/rh_trees").glob("*/tree.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["frontier"][0]["name"], "upstream")
            self.assertEqual(record["pending_dependencies"], ["upstream"])
            self.assertEqual(record["overall_status"], "conditional_on_dependencies")
            self.assertEqual(record["nodes"][0]["allowed_facts"][0]["claim_match_status"],
                             "pending")

    def test_unproved_root_still_queues_audited_allowed_fact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "harness/runs/local").mkdir(parents=True)
            (root / "src").mkdir()
            (root / "src/Upstream.lean").write_text(
                "theorem upstream : True := trivial\n", encoding="utf-8")
            local = root / "harness/runs/local/run.json"
            local.write_text(json.dumps({"rounds": [{
                "parent_gap": None, "status": "needs_revision",
                "sketch": "harness/runs/local/root.tex", "fact_audit": "audit",
                "allowed_facts": [{"kind": "theorem", "lean_name": "upstream",
                                   "claim": "True", "audit_status": "pending"}]}]}),
                encoding="utf-8")
            top = {"name": "riemannHypothesis", "source": "src/Main.lean", "line": 1}
            upstream = {"name": "upstream", "source": "src/Upstream.lean", "line": 1}
            with (patch.object(tree, "ROOT", root),
                  patch.object(tree, "declaration_index", return_value={"upstream": [upstream]}),
                  patch.object(tree, "find_root", return_value=top),
                  patch.object(tree, "project_dependencies", return_value=([], [])),
                  patch.object(tree, "run_local", return_value=(
                      "round_limit_reached", "harness/runs/local/run.json"))):
                tree.main(["--max-nodes", "1"])
            record = json.loads(next((root / "harness/rh_trees").glob("*/tree.json"))
                                .read_text(encoding="utf-8"))
            self.assertEqual(record["frontier"][0]["name"], "upstream")

    def test_dependency_failure_and_cycle_propagate(self):
        nodes = [
            {"name": "root", "local_status": "local_informal_passed",
             "dependencies": [{"name": "child"}]},
            {"name": "child", "local_status": "round_limit_reached", "dependencies": []},
        ]
        states, cycles = tree.dependency_state(nodes)
        self.assertEqual(states["root"], "blocked_by_dependency")
        self.assertEqual(cycles, [])
        nodes[1]["local_status"] = "local_informal_passed"
        nodes[1]["dependencies"] = [{"name": "root"}]
        states, cycles = tree.dependency_state(nodes)
        self.assertEqual(states["root"], "cycle")
        self.assertEqual(cycles, [["root", "child", "root"]])


if __name__ == "__main__":
    unittest.main()
