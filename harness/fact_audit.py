"""Check allowed fact descriptions in standalone or combined informal review."""

from __future__ import annotations

import json
import hashlib
import re
import subprocess
import tempfile
from pathlib import Path

try:
    from . import run_rh_sketch_tree as tree
except ImportError:
    import run_rh_sketch_tree as tree


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "harness/prompts/fact_audit.schema.json"
NAMED_INSTANCE = re.compile(
    r"^\s*(?:@\[[^]]*\]\s*)*(?:(?:private|protected|noncomputable|scoped|local)\s+)*"
    r"instance\s+(?:\([^)]*\)\s*)?([^\s(:{⦃\[]+)\s*(?=[:({⦃\[])"
)


def instance_statement(lines: list[str], line: int, match: re.Match) -> str | None:
    """Read the explicit type of a named instance, including ones defined with where."""
    end = next((i for i in range(line, len(lines)) if tree.NEXT_COMMAND.match(lines[i])), len(lines))
    tail = "\n".join([lines[line - 1][match.end():], *lines[line:end]])
    depth = 0
    has_type = False
    for token in re.finditer(r":=|\bwhere\b|[:([{⦃)\]}⦄]", tail):
        value = token.group()
        if value in ("(", "[", "{", "⦃"):
            depth += 1
        elif value in (")", "]", "}", "⦄"):
            depth -= 1
        elif depth == 0:
            if value == ":":
                has_type = True
            else:
                return (match.string[:match.end()] + tail[:token.start()]).strip() if has_type else None
    return None


def verify_location(name: str, source: object, line: object) -> tuple[dict | None, str]:
    """Check an AI-supplied declaration against the actual project or Mathlib source."""
    if (not isinstance(source, str) or not source or Path(source).is_absolute()
            or not isinstance(line, int)
            or isinstance(line, bool) or line < 1):
        return None, "missing or invalid declaration location"
    file = (ROOT / source).resolve()
    project = (ROOT / "src").resolve()
    library = (ROOT / ".lake/packages/mathlib/Mathlib").resolve()
    if not (file.is_relative_to(project) or file.is_relative_to(library)):
        return None, "declaration location is outside project and Mathlib source"
    if not file.is_file():
        return None, "declaration source file does not exist"
    source_bytes = file.read_bytes()
    actual_hash = hashlib.sha256(source_bytes).hexdigest()
    lines = source_bytes.decode("utf-8").splitlines()
    if line > len(lines):
        return None, "declaration line is outside the source file"
    instance = NAMED_INSTANCE.match(lines[line - 1])
    match = instance or tree.DECL.match(lines[line - 1])
    if match is None:
        return None, "declaration line is not a theorem, lemma, or named instance"
    relative = file.relative_to(ROOT).as_posix()
    written = match.group(1)
    namespace = (tree.mathlib_namespace_at(relative, line) if file.is_relative_to(library)
                 else tree.namespace_at(relative, line))
    actual_name = (written.removeprefix("_root_.") if written.startswith("_root_.") else
                   f"{namespace}.{written}" if namespace else written)
    if actual_name != name:
        return None, f"declaration name is {actual_name}, not {name}"
    try:
        statement = (instance_statement(lines, line, instance) if instance else
                     tree.declaration_statement({"name": name, "source": relative, "line": line}))
    except ValueError as exc:
        return None, str(exc)
    if statement is None:
        return None, "could not locate the explicit type of the named instance"
    return {"source": relative, "line": line, "source_sha256": actual_hash,
            "lean_declaration": statement,
            "scope_variables": tree.mathlib_variable_context(relative, line),
            "lean_type": None, "verification_level": "mathlib_source" if
            file.is_relative_to(library) else None,
            "audit_status": "trusted_library" if file.is_relative_to(library)
            else "pending_dependency"}, ""


def find_named_instance(name: str) -> dict | None:
    """Resolve an explicit instance name without changing the theorem dependency scanner."""
    roots = [path for path in ("src", ".lake/packages/mathlib/Mathlib") if (ROOT / path).is_dir()]
    if not roots:
        return None
    basename = re.escape(name.rsplit(".", 1)[-1])
    pattern = rf"\binstance\s+(?:\([^)]*\)\s*)?(?:[^\s.:]+\.)*{basename}(?:\s|[:(\[{{⦃])"
    result = subprocess.run(["rg", "-n", "--no-heading", "-g", "*.lean", pattern, *roots],
                            cwd=ROOT, capture_output=True, text=True)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Named instance search failed: {result.stderr.strip()}")
    matches = []
    for entry in result.stdout.splitlines():
        source, line, content = entry.split(":", 2)
        if NAMED_INSTANCE.match(content):
            location, _ = verify_location(name, source, int(line))
            if location is not None:
                matches.append(location)
    return matches[0] if len(matches) == 1 else None


def prepare(facts: list[dict], target: str, directory: Path) -> tuple[list[dict], str]:
    """Resolve fact names before either standalone or combined review."""
    directory.mkdir()
    index = tree.declaration_index() if any(f.get("kind") != "background" for f in facts) else {}
    bound, _ = tree.resolve_allowed_facts(facts, index, target)
    for fact in bound:
        if fact.get("kind") == "theorem" and fact["audit_status"] == "unresolved_declaration":
            location = find_named_instance(fact["lean_name"])
            if location is not None:
                fact.update(location, claim_match_status="pending")
    unresolved = [f for f in bound if (
        f.get("audit_status") not in ("pending_dependency", "trusted_background",
                                      "trusted_library", "unresolved_declaration")
        or (f.get("audit_status") == "unresolved_declaration"
            and f.get("kind") != "theorem"))]
    if unresolved:
        reason = "Unresolved Allowed facts: " + "; ".join(
            f.get("lean_name") or f.get("claim", "") for f in unresolved)
        (directory / "result.json").write_text(json.dumps({"facts": bound, "issue": reason},
                                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return bound, reason
    return bound, ""


def apply_verdicts(bound: list[dict], verdicts: list[dict], directory: Path) -> tuple[bool, list[dict], str]:
    """Check one AI fact verdict set and fill trusted locations and hashes locally."""
    labels = [f.get("lean_name") or "background:basic" for f in bound]
    if (not isinstance(verdicts, list)
            or any(not isinstance(item, dict) for item in verdicts)
            or [item.get("lean_name") for item in verdicts] != labels
            or any(item.get("status") not in ("entailed", "mismatch", "uncertain")
                   or not item.get("reason", "").strip()
                   or any(key not in item for key in ("source", "line"))
                   for item in verdicts)):
        raise RuntimeError("Allowed fact audit returned incomplete verdicts")
    for fact, verdict in zip(bound, verdicts):
        fact.pop("location_error", None)
        status, reason = verdict["status"], verdict["reason"]
        if fact["kind"] == "theorem" and status == "entailed":
            location, error = verify_location(fact["lean_name"], verdict["source"],
                                              verdict["line"])
            if error:
                fact["location_error"] = error
                status, reason = "uncertain", f"Location verification failed: {error}"
            else:
                fact.update(location)
        fact["claim_match_status"] = "informally_entailed" if status == "entailed" else status
        fact["claim_match_reason"] = reason
        fact["audit_status"] = (
            ("trusted_background" if fact["kind"] == "background" else
             "trusted_library" if fact["audit_status"] == "trusted_library" else
             "pending_dependency")
            if status == "entailed" else
            "insufficient_evidence" if status == "uncertain" else "claim_mismatch")
    ok = all(item["claim_match_status"] == "informally_entailed" for item in bound)
    reason = "" if ok else "; ".join(
        f"{item.get('lean_name')}: {item['claim_match_reason']}" for item in bound
        if item["claim_match_status"] != "informally_entailed")
    (directory / "result.json").write_text(json.dumps({"facts": bound, "issue": reason or None},
                                               indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return ok, bound, reason


def audit(facts: list[dict], target: str, directory: Path,
          model: str | None = None) -> tuple[bool, list[dict], str]:
    """Return whether every claim is supported; theorem proof status remains open."""
    bound, unresolved_issue = prepare(facts, target, directory)
    if unresolved_issue:
        return False, bound, unresolved_issue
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
        "for checking the source or Lean type. If no location is supplied, search the "
        "repository yourself. Return the exact source path relative to the repository "
        "and one-based declaration line for every located theorem. The program computes "
        "the source SHA-256; do not return one. "
        "The theorem label also accepts explicitly named instances. For an instance, "
        "verify its exact type and how it supplies the claimed prerequisite. "
        "Use null for both location fields if you cannot find it. "
        "A theorem can be entailed only if you located its exact Lean declaration. "
        "Judge only whether each claim follows from its exact declaration, not whether "
        "that declaration's proof has been reviewed. A project theorem whose claim "
        "matches its declaration must receive status entailed even though its proof "
        "remains a pending dependency; the program records that dependency separately. "
        "For example, if the declaration states 64 < P.d and the claim is 64 < P.d "
        "for every P : Parameters, return entailed, not uncertain, solely because the "
        "project theorem's proof has not been reviewed. Do not treat the declaration "
        "as proof of the current goal. Do not inspect the target theorem's proof, prove "
        "any theorem, or modify files. The goal is provided only to detect circular "
        "restatements. Choose entailed only if the claim is no stronger than the "
        "declaration; otherwise choose mismatch or uncertain. Give a concrete reason "
        "and cite the source or Lean "
        "check used for every theorem verdict.\n\n"
        f"Current goal: {target}\n\n"
        + json.dumps([{"lean_name": label, "kind": f["kind"], "claim": f["claim"],
                       "source": f.get("source"), "line": f.get("line"),
                       "lean_declaration": f.get("lean_declaration"),
                       "scope_variables": f.get("scope_variables")}
                      for label, f in zip(labels, candidates)],
                     indent=2, ensure_ascii=False)
    )
    (directory / "input.txt").write_text(prompt, encoding="utf-8")
    answer_path = directory / "answer.json"
    with tempfile.TemporaryDirectory(prefix="fact-audit-") as workspace:
        command = ["codex", "exec", "--ephemeral", "--ignore-user-config", "--sandbox",
                   "read-only", "--skip-git-repo-check", "--cd", workspace, "--json",
                   "--output-schema", str(SCHEMA), "--output-last-message", str(answer_path)]
        command += ["--model", model or "gpt-6-luna"]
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
    try:
        return apply_verdicts(bound, answer.get("facts", []), directory)
    except RuntimeError as exc:
        raise RuntimeError(f"{exc}; see {directory}") from exc
