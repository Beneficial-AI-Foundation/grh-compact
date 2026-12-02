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
