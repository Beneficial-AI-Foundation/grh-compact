#!/usr/bin/env python3
"""Summarize the project dependency graph in a probe-lean extract."""

import argparse
import hashlib
import json
from collections import Counter, deque
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROOTS = (
    "riemannHypothesis",
    "riemannZeta_eq_zero_re",
    "LFunction_ne_zero_of_half_lt_re",
    "LFunction_eq_zero_re",
    "LFunction_eq_zero_re_of_isPrimitive",
)
# The earlier lexical scanner omitted the enclosing `namespace Data` here.
SOURCE_SCAN_ALIASES = {"HasLogBound.pos": "Data.HasLogBound.pos"}


def closure(data, roots, field):
    queue = deque(("probe:" + root, 0) for root in roots)
    reached = {}
    absent = set()
    while queue:
        key, depth = queue.popleft()
        if key in reached or key in absent:
            continue
        atom = data.get(key)
        if atom is None:
            absent.add(key)
            continue
        reached[key] = depth
        queue.extend((dependency, depth + 1) for dependency in atom.get(field, []))
    return reached, absent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extract", type=Path)
    parser.add_argument("--review-audit", type=Path,
                        default=Path("harness/audits/grh_frontier_reviewed_20261204.audit"))
    parser.add_argument("--output", type=Path,
                        default=Path("harness/audits/grh_probe_20261204.audit"))
    args = parser.parse_args()
    extract_path = ROOT / args.extract
    raw = extract_path.read_bytes()
    extract = json.loads(raw)
    data = extract["data"]
    review = json.loads((ROOT / args.review_audit).read_text())
    if extract["source"]["commit"] != review["git_head"]:
        raise ValueError("probe commit does not match reviewed audit commit")
    if any("probe:" + root not in data for root in ROOTS):
        raise ValueError("probe is missing a main conclusion")

    proof, missing_proof = closure(data, ROOTS, "term-dependencies")
    all_deps, missing_all = closure(data, ROOTS, "dependencies")
    reviewed = {SOURCE_SCAN_ALIASES.get(name, name)
                for name in review["reviewed_targets"]}
    proof_theorems = {key.removeprefix("probe:") for key in proof
                      if data[key].get("kind") == "theorem"}
    source_candidates = {SOURCE_SCAN_ALIASES.get(node["name"], node["name"])
                         for node in review["nodes"]}
    missing_candidates = sorted(source_candidates - proof_theorems)
    priority = [
        {"name": key.removeprefix("probe:"), "depth": depth,
         "module": data[key].get("code-module"),
         "generated": data[key].get("is-lean-generated", False)}
        for key, depth in sorted(proof.items(), key=lambda item: (item[1], item[0]))
        if data[key].get("kind") == "theorem"
        and key.removeprefix("probe:") not in reviewed
        and not data[key].get("is-lean-generated", False)
    ][:40]
    result = {
        "schema": "grh-probe-audit/v1",
        "extract": str(args.extract),
        "extract_sha256": hashlib.sha256(raw).hexdigest(),
        "probe_tool": extract["tool"],
        "probe_source": extract["source"],
        "review_audit": str(args.review_audit),
        "roots": list(ROOTS),
        "proof_term_closure": {
            "declarations": len(proof),
            "theorems": len(proof_theorems),
            "kinds": dict(sorted(Counter(data[key].get("kind") for key in proof).items())),
            "generated_declarations": sum(bool(data[key].get("is-lean-generated")) for key in proof),
            "reviewed_theorems": sorted(proof_theorems & reviewed),
            "reviewed_theorem_count": len(proof_theorems & reviewed),
            "missing_dependency_atoms": sorted(missing_proof),
            "maximum_depth": max(proof.values()),
        },
        "type_and_term_closure": {
            "declarations": len(all_deps),
            "theorems": sum(data[key].get("kind") == "theorem" for key in all_deps),
            "missing_dependency_atoms": sorted(missing_all),
        },
        "source_scan_comparison": {
            "qualified_name_corrections": SOURCE_SCAN_ALIASES,
            "candidate_count": len(source_candidates),
            "candidates_reachable_by_probe_name": len(source_candidates & proof_theorems),
            "candidates_absent_by_name": missing_candidates,
            "reviewed_not_reachable_by_probe_name": sorted(reviewed - proof_theorems),
        },
        "first_unreviewed_non_generated_theorems": priority,
        "interpretation": "Probe dependencies are elaborated constant references; these counts do not imply every theorem needs a separate informal proof.",
    }
    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(output.relative_to(ROOT))
    print(f"proof declarations={len(proof)} theorems={len(proof_theorems)} "
          f"reviewed={len(proof_theorems & reviewed)}")
    print(f"all declarations={len(all_deps)} missing atoms={len(missing_all)}")
    print(f"source candidates matched={len(source_candidates & proof_theorems)}/{len(source_candidates)}")


if __name__ == "__main__":
    main()
