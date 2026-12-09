#!/usr/bin/env python3
"""Reconcile passing informal proofs and report the remaining review frontier.

The retry queue is advisory. It never launches a generator or treats a failed
draft as a reviewed proof.
"""

from __future__ import annotations

import json
from pathlib import Path

try:
    from .advance_informal_fact_coverage import (BASE_AUDIT, ROOT, failed_runs,
                                                  passing_runs, reconcile, select_next)
    from .check_informal_fact_coverage import check
except ImportError:
    from advance_informal_fact_coverage import (BASE_AUDIT, ROOT, failed_runs,
                                                passing_runs, reconcile, select_next)
    from check_informal_fact_coverage import check


REPORT = ROOT / "harness/audits/informal_stuck_report.audit"
QUEUE = ROOT / "harness/targets/informal_retry_queue.queue"


def relative(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def summarize_failure(path: Path) -> dict:
    run = json.loads(path.read_text(encoding="utf-8"))
    attempts = run.get("proof_attempts", [])
    reviewed = [item for item in attempts if item.get("status") == "full_proof_review_failed"]
    if reviewed:
        # A reviewed draft is more useful for mathematical repair than a later
        # draft that failed syntax or fact validation.
        best = min(reviewed, key=lambda item: (
            len(item.get("unresolved_obligations") or []), -item.get("number", 0)))
        problems = best.get("unresolved_obligations") or []
        if all(problem.startswith("display evidence insufficient:") for problem in problems):
            kind = "evidence_gap"
            action = "supply_exact_source_correspondence"
        else:
            kind = "mathematical_review_gap"
            action = "repair_reviewed_draft"
    else:
        invalid = [item for item in attempts if item.get("status") == "invalid_full_proof"]
        best = invalid[-1] if invalid else (attempts[-1] if attempts else {})
        problems = [best["issue"]] if best.get("issue") else []
        kind = "validation_or_fact_gate"
        action = "repair_validation_or_fact_list"
    return {
        "run": relative(path), "category": kind, "next_action": action,
        "best_attempt": best.get("number"), "best_draft": best.get("full_proof"),
        "allowed_facts_bundle": best.get("full_proof_bundle"),
        "problems": problems,
        "repair_suggestions": best.get("repair_suggestions") or run.get("repair_suggestions") or [],
    }


def report() -> tuple[dict, dict]:
    base = json.loads(BASE_AUDIT.read_text(encoding="utf-8"))
    initial_missing = set(check(ROOT, BASE_AUDIT, base["roots"])["missing_proofs"])
    reused = passing_runs(initial_missing)
    audit, coverage, _ = reconcile(base, reused)
    failed = failed_runs(set(coverage["missing_proofs"]))
    remaining = set(coverage["missing_proofs"])
    ordered = []
    while remaining:
        selected = select_next(coverage, audit, set(coverage["missing_proofs"]) - remaining)
        if selected is None:
            break
        ordered.append(selected)
        remaining.remove(selected[0])
    items = []
    for name, source, line in ordered:
        item = {"target": name, "source": source, "declaration_line": line}
        if name in failed:
            item.update(summarize_failure(failed[name]))
        else:
            item.update(category="not_attempted", next_action="generate_medium_pass",
                        run=None, best_attempt=None, best_draft=None,
                        allowed_facts_bundle=None, problems=[], repair_suggestions=[])
        items.append(item)
    result = {
        "schema": "informal-stuck-report/v1", "coverage": relative(ROOT /
            "harness/audits/informal_auto_coverage.audit"),
        "coverage_status": coverage["status"],
        "reviewed_targets": len(audit["reviewed_targets"]),
        "missing_targets": len(coverage["missing_proofs"]),
        "unlocated_targets": sorted(remaining),
        "items": items,
    }
    queue = {"schema": "informal-retry-queue/v1", "source_report": relative(REPORT),
             "items": [{key: item[key] for key in (
                 "target", "source", "declaration_line", "run", "category", "next_action",
                 "best_attempt", "best_draft")}
                       for item in items]}
    return result, queue


def main() -> None:
    result, queue = report()
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    QUEUE.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Reviewed: {result['reviewed_targets']}; missing: {result['missing_targets']}")
    print(f"Report: {REPORT}\nRetry queue: {QUEUE}")


if __name__ == "__main__":
    main()
