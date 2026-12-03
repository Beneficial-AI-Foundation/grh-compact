"""Check sketch fact descriptions before any gap or main-line review."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

try:
    from . import run_rh_sketch_tree as tree
except ImportError:
    import run_rh_sketch_tree as tree


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "harness/prompts/fact_audit.schema.json"


def audit(facts: list[dict], target: str, directory: Path,
          model: str | None = None) -> tuple[bool, list[dict], str]:
    """Return whether every claim is supported; theorem proof status remains open."""
    directory.mkdir()
    index = tree.declaration_index() if any(f.get("kind") != "background" for f in facts) else {}
    bound, _ = tree.resolve_allowed_facts(facts, index, target)
    unresolved = [f for f in bound if f.get("audit_status") not in
                  ("pending_dependency", "trusted_background", "trusted_library")]
    if unresolved:
        reason = "Unresolved Allowed facts: " + "; ".join(
            f.get("lean_name") or f.get("claim", "") for f in unresolved)
        (directory / "result.json").write_text(json.dumps({"facts": bound, "issue": reason},
                                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return False, bound, reason
    if not bound:
        (directory / "result.json").write_text(
            json.dumps({"facts": [], "issue": None}, indent=2) + "\n", encoding="utf-8")
        return True, [], ""
    candidates = bound
    labels = [f.get("lean_name") or "background:basic" for f in candidates]
    prompt = (
        "Independently check every Allowed fact before the proof review. You may read "
        f"the repository at {ROOT} and run read-only Lean checks there. For a theorem, "
        "check whether its informal claim follows from the actual Lean declaration, "
        "including elaborated implicit parameters. Use the supplied source location to "
        "inspect the declaration, active scope, and definitions needed to interpret it. "
        "When practical, use Lean to check the complete type; if the module cannot be "
        "imported, inspect the source and report the limitation in your reason. "
        "Compare all hypotheses, quantifiers, domains and conclusions. For a background "
        "item, choose entailed only if it contains elementary logic or arithmetic and no "
        "substantive named theorem or new mathematical assumption. "
        "The written declaration and variable list are navigation hints, not a substitute "
        "for checking the source or Lean type. Do not treat a project declaration as "
        "proved merely because it exists: project facts remain pending dependencies. "
        "Do not inspect the target theorem's proof, prove any theorem, or modify files. "
        "The goal is provided only to detect circular restatements. "
        "Choose entailed only if the claim is no stronger than the declaration; otherwise "
        "choose mismatch or uncertain. Give a concrete reason and cite the source or Lean "
        "check used for every theorem verdict.\n\n"
        f"Current goal: {target}\n\n"
        + json.dumps([{"lean_name": label, "kind": f["kind"], "claim": f["claim"],
                       "source": f.get("source"), "line": f.get("line"),
                       "lean_declaration": f.get("lean_declaration"),
                       "scope_variables": f.get("scope_variables"),
                       "source_sha256": f.get("source_sha256")}
                      for label, f in zip(labels, candidates)],
                     indent=2, ensure_ascii=False)
    )
    (directory / "input.txt").write_text(prompt, encoding="utf-8")
    answer_path = directory / "answer.json"
    with tempfile.TemporaryDirectory(prefix="fact-audit-") as workspace:
        command = ["codex", "exec", "--ephemeral", "--ignore-user-config", "--sandbox",
                   "read-only", "--skip-git-repo-check", "--cd", workspace, "--json",
                   "--output-schema", str(SCHEMA), "--output-last-message", str(answer_path)]
        if model:
            command += ["--model", model]
        result = subprocess.run([*command, "-"], input=prompt, text=True,
                                capture_output=True, cwd=workspace)
    (directory / "events.jsonl").write_text(result.stdout, encoding="utf-8")
    (directory / "stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode or not answer_path.is_file():
        raise RuntimeError(f"Allowed fact audit failed; see {directory}")
    events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if (not any(event.get("type") == "turn.completed" for event in events)
            or any(event.get("type") in ("turn.failed", "error") for event in events)):
        raise RuntimeError(f"Allowed fact audit did not finish; see {directory}")
    answer = json.loads(answer_path.read_text(encoding="utf-8"))
    verdicts = answer.get("facts", [])
    if ([item.get("lean_name") for item in verdicts] != labels
            or any(item.get("status") not in ("entailed", "mismatch", "uncertain")
                   or not item.get("reason", "").strip() for item in verdicts)):
        raise RuntimeError(f"Allowed fact audit returned incomplete verdicts; see {directory}")
    for fact, verdict in zip(candidates, verdicts):
        fact["claim_match_status"] = "informally_entailed" if verdict["status"] == "entailed" else verdict["status"]
        fact["claim_match_reason"] = verdict["reason"]
        fact["audit_status"] = (
            ("trusted_background" if fact["kind"] == "background" else
             "trusted_library" if fact["audit_status"] == "trusted_library" else
             "pending_dependency")
            if verdict["status"] == "entailed" else
            "insufficient_evidence" if verdict["status"] == "uncertain" else "claim_mismatch")
    ok = all(item["status"] == "entailed" for item in verdicts)
    reason = "" if ok else "; ".join(
        f"{item['lean_name']}: {item['reason']}" for item in verdicts if item["status"] != "entailed")
    (directory / "result.json").write_text(json.dumps({"facts": bound, "issue": reason or None},
                                               indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return ok, bound, reason
