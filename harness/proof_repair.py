"""Turn a failed full-proof attempt into a focused, auditable repair request."""

from __future__ import annotations

import json
from pathlib import Path


def failure_kind(attempt: dict) -> str:
    issue = attempt.get("issue", "")
    if issue.startswith(("LaTeX compilation failed", "LaTeX repair exhausted")):
        return "latex"
    if issue.startswith("invalid allowed fact"):
        return "fact_manifest"
    if issue.startswith("Allowed facts audit failed"):
        return "fact_audit"
    if attempt.get("status") == "full_proof_review_failed":
        return "argument"
    return "format"


def repair_request(attempt: dict, root: Path) -> str:
    """Include the prior artifact and precise failure without trusting it as a premise."""
    kind = failure_kind(attempt)
    directions = {
        "latex": "Fix LaTeX syntax first. Preserve the mathematical argument and fact list unless a change is necessary.",
        "fact_manifest": "Correct the malformed or self-referential fact entry. Verify each exact Lean name; never rename a theorem by guessing.",
        "fact_audit": "Repair the disputed fact claims and any separately reported argument defects. For an unresolved name, locate its exact declaration or replace it with a verified fact. For missing context, inspect the source scope and complete Lean type before deciding whether the claim needs changing. If no valid replacement exists, state the missing step as a numbered Gap.",
        "argument": "Repair the reviewer's exact logical objections. Keep sound steps and verified facts; do not assume the missing hypothesis or restate the goal as a fact.",
        "format": "Repair the reported document or bundle format error while preserving valid mathematics.",
    }
    parts = [f"Failure category: {kind}", directions[kind]]
    if attempt.get("issue"):
        parts.append("Failure: " + attempt["issue"])
    if attempt.get("unresolved_obligations"):
        parts.append("Review objections: " + json.dumps(
            attempt["unresolved_obligations"], ensure_ascii=False))
    if attempt.get("repair_suggestions"):
        parts.append("Reviewer repair suggestions (verify before applying): " + json.dumps(
            attempt["repair_suggestions"], ensure_ascii=False))
    audit = attempt.get("fact_audit")
    if audit:
        result = root / audit / "result.json"
        if result.is_file():
            facts = json.loads(result.read_text(encoding="utf-8")).get("facts", [])
            disputed = [{key: fact.get(key) for key in (
                "lean_name", "claim", "audit_status", "claim_match_status",
                "claim_match_reason", "lean_declaration", "scope_variables")}
                for fact in facts if fact.get("audit_status") not in (
                    "pending_dependency", "trusted_library", "trusted_background")]
            if disputed:
                parts.append("Disputed fact evidence: " + json.dumps(disputed, ensure_ascii=False))
    bundle = attempt.get("full_proof_bundle")
    if bundle and (root / bundle).is_file():
        parts.append("Previous structured bundle (revise this draft):\n```json\n" +
                     (root / bundle).read_text(encoding="utf-8") + "\n```")
    if any("Lean check" in issue or "Lean checks" in issue
           for issue in attempt.get("unresolved_obligations", [])):
        parts.append("Current policy overrides requests for Lean check output: remove claims that "
                     "a Lean check proves the target, and supply the mathematical argument "
                     "instead. Checking prerequisite types remains permitted.")
    parts.append("Return the complete revised bundle. Preserve valid steps, and do not treat the previous draft as an established fact.")
    return "\n\n".join(parts)
