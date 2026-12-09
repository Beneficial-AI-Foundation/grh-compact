"""Check selection of useful direct references from a probe extract."""

import json
import tempfile
import unittest
from pathlib import Path

from harness.probe_dependencies import context


class ProbeDependenciesTest(unittest.TestCase):
    def test_source_matched_external_and_project_references(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "probe.json"
            path.write_text(json.dumps({
                "schema": "probe-lean/extract", "source": {"commit": "old"},
                "data": {"probe:goal": {
                    "term-dependencies": ["probe:helper"],
                    "term-dependencies-external": ["probe:mellin_comp_rpow",
                                                   "probe:hasSum_mellin_pi_mul_sq",
                                                   "probe:unrelated_theorem", "probe:congrArg"]}}}))
            source = ("lemma goal : True := by\n"
                      "  exact mellin_comp_rpow\n"
                      "  exact hasSum_mellin_pi_mul_sq\n"
                      "lemma later : True := unrelated_theorem\n")
            summary, record = context(path, source, "goal", 1, "new")
            self.assertIn("helper", summary)
            self.assertIn("mellin_comp_rpow", summary)
            self.assertIn("hasSum_mellin_pi_mul_sq", summary)
            self.assertNotIn("unrelated_theorem", summary)
            self.assertNotIn("congrArg", summary)
            self.assertIn("differs from the current checkout", summary)
            self.assertEqual(record["source_matched_external_count"], 2)


if __name__ == "__main__":
    unittest.main()
