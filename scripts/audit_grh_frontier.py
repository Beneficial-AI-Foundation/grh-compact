#!/usr/bin/env python3
"""Freeze the reviewed batch and scan the first two levels of GRH dependencies.

This is a source-reference inventory, not an elaborated Lean dependency graph.
"""

import hashlib
import json
import subprocess
import argparse
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from harness.run_rh_sketch_tree import declaration_index, project_dependencies, qualified


ROOT = Path(__file__).resolve().parents[1]
BATCH = Path("harness/batches/20261203T032654Z/batch.json")
ROOTS = (
    "riemannHypothesis", "riemannZeta_eq_zero_re",
    "LFunction_ne_zero_of_half_lt_re", "LFunction_eq_zero_re",
    "LFunction_eq_zero_re_of_isPrimitive",
)


def digest(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-depth", type=int, default=2)
    parser.add_argument("--output", type=Path,
                        default=Path("harness/audits/grh_frontier_20261204.audit"))
    parser.add_argument("--additional-run", type=Path, action="append", default=[])
    args = parser.parse_args()
    if args.max_depth < 0:
        parser.error("max-depth must be nonnegative")
    batch = json.loads((ROOT / BATCH).read_text())
    index = declaration_index()
    by_name = {}
    for candidates in index.values():
        for candidate in candidates:
            item = qualified(candidate)
            by_name.setdefault(item["name"], []).append(item)
    reviewed = {}
    additional_items = []
    for run_path in args.additional_run:
        run = json.loads((ROOT / run_path).read_text())
        additional_items.append({"target": run["target"], "source": run["source"],
                                 "run": str(run_path)})
    for item in [*batch["items"], *additional_items]:
        run_path = Path(item["run"])
        run = json.loads((ROOT / run_path).read_text())
        proof_path = Path(run["full_proof"])
        source_path = Path(item["source"])
        passed = next((attempt for attempt in run["proof_attempts"]
                       if attempt["status"] == "full_proof_review_passed"
                       and attempt.get("full_proof") == str(proof_path)), None)
        if passed is None:
            raise ValueError(f"no passing review for {item['target']}")
        bundle_path = Path(passed["full_proof_bundle"])
        reviewed[item["target"]] = {
            "run": str(run_path), "run_sha256": digest(run_path),
            "proof": str(proof_path), "proof_sha256": digest(proof_path),
            "recorded_proof_sha256_matches": digest(proof_path) == run["full_proof_sha256"],
            "bundle": str(bundle_path), "bundle_sha256": digest(bundle_path),
            "recorded_bundle_sha256_matches": digest(bundle_path) == passed["full_proof_bundle_sha256"],
            "fact_audit": passed.get("fact_audit"),
            "review": passed.get("review"), "recorded_review_sha256": passed.get("review_sha256"),
            "source": str(source_path), "source_sha256": digest(source_path),
            "recorded_source_sha256_matches": digest(source_path) == run["source_sha256"],
            "full_proof_status": run["full_proof_status"],
        }
    queue = deque((name, 0) for name in ROOTS)
    seen = set()
    nodes = []
    while queue:
        name, depth = queue.popleft()
        if name in seen:
            continue
        seen.add(name)
        matches = by_name.get(name, [])
        if len(matches) != 1:
            nodes.append({"name": name, "depth": depth, "status": "unresolved_declaration",
                          "matches": matches})
            continue
        item = matches[0]
        try:
            deps, ambiguous = project_dependencies(item, index)
            deps = sorted({d["name"] for d in deps})
            status = "source_scan_only"
        except ValueError as exc:
            deps, ambiguous, status = [], [], "source_parse_failed"
            item["error"] = str(exc)
        nodes.append({**item, "depth": depth, "status": status,
                      "source_sha256": digest(item["source"]),
                      "reviewed": name in reviewed,
                      "dependencies": deps, "ambiguous_references": ambiguous})
        if depth < args.max_depth:
            queue.extend((dep, depth + 1) for dep in deps)
    status = subprocess.run(["git", "status", "--porcelain=v1"], cwd=ROOT,
                            text=True, capture_output=True, check=True).stdout.splitlines()
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                          text=True, capture_output=True, check=True).stdout.strip()
    record = {
        "schema": "grh-frontier-audit/v1", "generated_utc": datetime.now(timezone.utc).isoformat(),
        "git_head": head, "worktree_status_before_audit": status,
        "lean_toolchain": (ROOT / "lean-toolchain").read_text().strip(),
        "lake_manifest_sha256": digest(Path("lake-manifest.json")),
        "batch": str(BATCH), "batch_sha256": digest(BATCH),
        "additional_runs": [str(path) for path in args.additional_run],
        "targets_file": "harness/targets/rh20.json",
        "targets_file_sha256": digest(Path("harness/targets/rh20.json")),
        "reviewed_targets": reviewed, "roots": ROOTS,
        "scan_depth": args.max_depth, "scan_method": "source-reference heuristic",
        "closure_status": "not_established", "nodes": nodes,
    }
    out = ROOT / args.output
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(out.relative_to(ROOT))
    print(f"reviewed={len(reviewed)} proof_hash_matches="
          f"{sum(x['recorded_proof_sha256_matches'] for x in reviewed.values())} "
          f"source_hash_matches={sum(x['recorded_source_sha256_matches'] for x in reviewed.values())}")
    print(f"scanned_nodes={len(nodes)} reviewed_scanned="
          f"{sum(x.get('reviewed', False) for x in nodes)}")


if __name__ == "__main__":
    main()
