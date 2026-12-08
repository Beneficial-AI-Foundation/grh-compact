"""Checks that historical PDF backfills remain usable after scheduler removal."""

import json
import tempfile
import unittest
from pathlib import Path

from backfill_recursive_sketch_pdfs import backfill


class BackfillRecursiveSketchPdfsTest(unittest.TestCase):
    def test_backfill_preserves_reviewed_tex_and_builds_linked_pdfs(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            root = run / "nodes/root"
            child = run / "nodes/root-g1"
            root.mkdir(parents=True)
            child.mkdir(parents=True)
            prefix = r"\documentclass{article}\begin{document}"
            suffix = r"\section*{Allowed facts}None.\end{document}"
            root_tex = prefix + (r"\section*{Main line}Main."
                                 r"\section*{Gaps to prove independently}"
                                 r"\textbf{Gap 1.} Prove P.") + suffix
            (root / "v1.tex").write_text(root_tex, encoding="utf-8")
            (child / "v1.tex").write_text(prefix + r"\section*{Main line}P."
                                           + r"\section*{Gaps to prove independently}" + suffix,
                                           encoding="utf-8")
            state = {"nodes": {
                "root": {"id": "root", "parent": None, "children": {"1": "root-g1"},
                         "version": 1},
                "root-g1": {"id": "root-g1", "parent": "root", "children": {},
                            "parent_gap": 1, "version": 1}}}
            (run / "state.json").write_text(json.dumps(state), encoding="utf-8")

            self.assertEqual(backfill(run), 2)
            self.assertEqual((root / "v1.tex").read_text(encoding="utf-8"), root_tex)
            self.assertTrue((root / "v1.pdf").is_file())
            self.assertTrue((child / "v1.pdf").is_file())


if __name__ == "__main__":
    unittest.main()
