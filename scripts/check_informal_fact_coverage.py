#!/usr/bin/env python3
"""Check the recursive Allowed facts closure of reviewed informal proofs.

This checks the saved proof inventory, not whether the prose lists every fact it uses.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUDIT = "harness/audits/grh_frontier_firstpass_20261205.audit"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root: Path, audit_path: Path, roots: list[str]) -> dict:
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    records = audit["reviewed_targets"]
    issues: list[dict] = []
    covered: set[str] = set()
    edges: set[tuple[str, str]] = set()

    def issue(kind: str, path: list[str], detail: str) -> None:
        issues.append({"kind": kind, "path": path, "detail": detail})

    def load_file(name: str, field: str, expected: str, path: list[str]) -> Path | None:
        file = root / name
        if not file.is_file():
            issue("missing_file", path, f"{field}: {name}")
            return None
        if sha256(file) != expected:
            issue("hash_mismatch", path, f"{field}: {name}")
            return None
        return file

    def visit(name: str, ancestors: list[str]) -> None:
        path = [*ancestors, name]
        if name in ancestors:
            issue("cycle", path, "project Allowed facts form a cycle")
            return
        if name in covered:
            return
        record = records.get(name)
        if record is None:
            issue("missing_reviewed_proof", path, f"no reviewed proof for {name}")
            return
        before = len(issues)
        required = ("run", "run_sha256", "proof", "proof_sha256", "bundle",
                    "bundle_sha256", "source", "source_sha256")
        if any(not record.get(field) for field in required):
            issue("invalid_record", path, "review audit lacks a required path or hash")
            return
        files = {field: load_file(record[field], field, record[field + "_sha256"], path)
                 for field in ("run", "proof", "bundle", "source")}
        if any(file is None for file in files.values()):
            return
        try:
            run = json.loads(files["run"].read_text(encoding="utf-8"))
            bundle = json.loads(files["bundle"].read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            issue("invalid_record", path, str(exc))
            return
        if (run.get("target") != name or run.get("source") != record["source"]
                or run.get("source_sha256") != record["source_sha256"]
                or run.get("full_proof_status") != "review_passed"
                or run.get("full_proof") != record["proof"]
                or run.get("full_proof_sha256") != record["proof_sha256"]):
            issue("invalid_record", path, "run does not match the reviewed proof and source")
            return
        attempts = [attempt for attempt in run.get("proof_attempts", [])
                    if attempt.get("status") == "full_proof_review_passed"
                    and attempt.get("full_proof") == record["proof"]]
        if len(attempts) != 1:
            issue("invalid_record", path, "expected one passing attempt for the reviewed proof")
            return
        attempt = attempts[0]
        if (attempt.get("full_proof_bundle") != record["bundle"]
                or attempt.get("full_proof_bundle_sha256") != record["bundle_sha256"]):
            issue("invalid_record", path, "passing attempt does not match the proof bundle")
            return
        if attempt.get("gap_numbers"):
            issue("unresolved_obligation", path, "reviewed proof has a Gap")
        facts = attempt.get("allowed_facts")
        raw_facts = bundle.get("allowed_facts")
        if not isinstance(facts, list) or not isinstance(raw_facts, list) or len(facts) != len(raw_facts):
            issue("invalid_record", path, "audited Allowed facts do not match the bundle")
            return
        for fact, raw in zip(facts, raw_facts):
            if any(fact.get(key) != value for key, value in raw.items()):
                issue("invalid_record", path, "audited Allowed fact differs from the bundle")
                return
        for fact in facts:
            status = fact.get("audit_status")
            if fact.get("claim_match_status") != "informally_entailed":
                issue("fact_not_verified", path, f"{fact.get('lean_name')}: claim not verified")
            if status == "pending_dependency":
                dependency = fact.get("lean_name")
                if not dependency:
                    issue("invalid_fact", path, "project fact has no Lean name")
                    continue
                edges.add((name, dependency))
                visit(dependency, path)
            elif status not in ("trusted_library", "trusted_background"):
                issue("invalid_fact", path, f"{fact.get('lean_name')}: unknown status {status}")
        if len(issues) == before:
            covered.add(name)

    for name in roots:
        visit(name, [])
    return {
        "schema": "informal-fact-coverage/v1",
        "review_audit": str(audit_path.relative_to(root)) if audit_path.is_relative_to(root)
                        else str(audit_path),
        "review_audit_sha256": sha256(audit_path),
        "roots": roots,
        "status": "covered" if not issues else "incomplete",
        "covered_proofs": sorted(covered),
        "project_dependencies": [{"from": parent, "to": child} for parent, child in sorted(edges)],
        "missing_proofs": sorted({item["path"][-1] for item in issues
                                  if item["kind"] == "missing_reviewed_proof"}),
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-audit", type=Path, default=Path(DEFAULT_AUDIT))
    parser.add_argument("--root", action="append", dest="roots",
                        help="root theorem; repeat to check multiple roots (default: audit roots)")
    parser.add_argument("--output", type=Path, help="write the JSON result to this path")
    args = parser.parse_args()
    audit_path = (ROOT / args.review_audit).resolve()
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    roots = args.roots or audit["roots"]
    result = check(ROOT, audit_path, roots)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = ROOT / args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
        print(f"{result['status']}: {len(result['covered_proofs'])} proofs, "
              f"{len(result['issues'])} issues; {output}")
    else:
        print(rendered, end="")
    return 0 if result["status"] == "covered" else 1


if __name__ == "__main__":
    raise SystemExit(main())
