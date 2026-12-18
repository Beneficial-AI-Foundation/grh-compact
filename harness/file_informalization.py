"""Draft a Lean file in one call, then review and repair its declarations individually."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.run_rh_sketch_tree import mathlib_variable_context
from harness.run_sketch_loop import ROOT, codex_generate, digest, write_json
from scripts.split_theorems import strip_comments


PROMPTS = ROOT / "harness/prompts"
SCHEMA = "informal-lean-file/v1"
THEOREMS = {"lemma", "theorem"}
DEFINITIONS = {"def", "abbrev", "opaque", "structure", "class", "inductive", "instance"}
MODIFIERS = r"(?:(?:private|protected|public|noncomputable|nonrec|unsafe|partial|local|scoped|meta)[ \t]+)*"
ATTRIBUTES = r"(?:@\[[^\n]*?\][ \t]*)*"
DECLARATION = re.compile(
    rf"^[ \t]*{ATTRIBUTES}{MODIFIERS}"
    r"(?P<kind>theorem|lemma|def|abbrev|opaque|structure|class inductive|class|inductive|instance|axiom)"
    r"[ \t]+(?P<name>«[^»]+»|[^\s(:\[{@]+)"
)
SCOPE = re.compile(rf"^[ \t]*{MODIFIERS}(namespace|section|mutual|end)\b(?:\s+(\S+))?")
ISSUE_KINDS = {"statement", "definition", "proof_gap", "reference", "lean_source"}


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def declarations(source: str) -> dict[int, dict]:
    """Index named source declarations and retain physical line numbers."""
    scopes: list[tuple[str, str]] = []
    index = {}
    clean = strip_comments(source)
    for line, content in enumerate(clean.splitlines(), 1):
        if scope := SCOPE.match(content):
            kind, name = scope.group(1), scope.group(2) or ""
            if kind == "end":
                if scopes:
                    scopes.pop()
            else:
                scopes.append((kind, name))
        if match := DECLARATION.match(content):
            kind, written = match.group("kind", "name")
            if written in {"where", "extends", ":="} or written.startswith(("⟨", "⟪")):
                continue
            prefix = ".".join(name for scope_kind, name in scopes if scope_kind == "namespace")
            name = written.removeprefix("_root_.")
            if prefix and not written.startswith("_root_."):
                name = f"{prefix}.{name}"
            index[line] = {"line": line, "name": name, "kind": kind.replace("class inductive", "inductive")}
    return index


def written_header(source: str, line: int) -> str:
    """Read a source header, ignoring assignments inside explicit binders."""
    raw = "\n".join(source.splitlines()[line - 1:])
    clean = strip_comments(raw)
    depth = 0
    for offset, char in enumerate(clean):
        if char in "([{⟨":
            depth += 1
        elif char in ")]}⟩":
            depth = max(0, depth - 1)
        elif not depth and clean.startswith(":=", offset):
            return raw[:offset].strip()
    return raw.splitlines()[0].strip()


def call_model(prompt: str, directory: Path, model: str, schema: str, effort: str) -> dict:
    directory.mkdir()
    (directory / "input.txt").write_text(prompt, encoding="utf-8")
    raw = codex_generate(prompt, directory, model, output_schema=PROMPTS / schema,
                         reasoning_effort=effort)
    events = [json.loads(row) for row in
              (directory / "generator_events.jsonl").read_text(encoding="utf-8").splitlines()
              if row.strip()]
    outcomes = [event for event in events
                if event.get("type") in {"turn.completed", "turn.failed", "error"}]
    if (not outcomes or outcomes[-1]["type"] != "turn.completed"
            or any(event["type"] == "turn.failed" or (
                event["type"] == "error"
                and not event.get("message", "").startswith("Reconnecting...")
            ) for event in outcomes)):
        raise RuntimeError(f"Codex call did not finish cleanly. See {directory}")
    return json.loads(raw)


def validate_drafts(answer: dict, expected: dict[int, dict], *, full: bool) -> dict[int, dict]:
    entries = {}
    for draft in answer["entries"]:
        line = draft["line"]
        if line not in expected or line in entries or draft["name"] != expected[line]["name"]:
            raise ValueError(f"Unexpected or duplicate draft declaration: {line} {draft['name']}")
        theorem = expected[line]["kind"] in THEOREMS
        if not draft["statement"].strip() or (theorem and not draft["steps"]) or any(
            not step["text"].strip() for step in draft["steps"]
        ):
            raise ValueError(f"Incomplete {expected[line]['kind']} draft for {draft['name']}")
        entries[line] = draft
    if full and entries.keys() != expected.keys():
        missing = [expected[line]["name"] for line in expected.keys() - entries.keys()]
        raise ValueError(f"Draft response omitted declarations: {', '.join(sorted(missing))}")
    return entries


def checked_references(draft: dict, target: dict, cache: dict) -> tuple[list[dict], list[dict]]:
    references, issues = [], []
    groups = [draft["references"], *(step["references"] for step in draft["steps"])]
    for step, group in enumerate(groups):
        for ref in group:
            source = (ROOT / ref["source"]).resolve()
            allowed = source.is_relative_to(ROOT / "src") or source.is_relative_to(
                ROOT / ".lake/packages"
            )
            if allowed and not Path(ref["source"]).is_absolute() and source.suffix == ".lean":
                if source not in cache and source.is_file():
                    data = source.read_bytes()
                    cache[source] = (declarations(data.decode("utf-8")), digest(data))
                index, source_hash = cache.get(source, ({}, None))
                item = index.get(ref["line"])
                if item and item["name"] == ref["name"]:
                    relative = source.relative_to(ROOT).as_posix()
                    if relative != target["source"] or ref["line"] < target["line"]:
                        references.append({**ref, "source": relative, "step": step,
                                           "source_sha256": source_hash})
                        continue
            issues.append({"kind": "reference", "line": target["line"], "step": step,
                           "problem": f"Unverified or unavailable prerequisite: {ref['name']} "
                                      f"({ref['source']}:{ref['line']}).",
                           "repair": "Locate the exact prerequisite declaration and cite it, "
                                     "or supply the mathematical argument directly."})
    return references, issues


def review_context(source: str, target: dict, drafts: dict[int, dict], cache: dict) -> dict:
    draft = drafts[target["line"]]
    references, issues = checked_references(draft, target, cache)
    local = {}
    for ref in references:
        if ref["source"] == target["source"] and ref["line"] in drafts:
            item = drafts[ref["line"]]
            local[ref["line"]] = {key: item[key] for key in ("line", "name", "statement")}
    context = {
        "target": target, "draft": draft, "verified_locations": references,
        "local_explanations": list(local.values()), "citation_issues": issues,
        "scope_variables": mathlib_variable_context(target["source"], target["line"]),
    }
    if target["kind"] in THEOREMS:
        context["written_header"] = written_header(source, target["line"])
    return context


def validate_review(review: dict, target: dict, context: dict, inventory: dict[int, dict]) -> None:
    if review["name"] != target["name"] or review["line"] != target["line"]:
        raise ValueError("Review addressed the wrong declaration")
    if review["closes"] != (not review["issues"]):
        raise ValueError("Review verdict contradicts its issues")
    allowed = {target["line"], *(item["line"] for item in context["local_explanations"]
                                 if inventory[item["line"]]["kind"] in DEFINITIONS)}
    for issue in review["issues"]:
        if (issue["kind"] not in ISSUE_KINDS or issue["line"] not in allowed
                or (issue["line"] != target["line"] and issue["kind"] != "definition")
                or not 0 <= issue["step"] <= len(context["draft"]["steps"])
                or not issue["problem"].strip() or not issue["repair"].strip()):
            raise ValueError(f"Review returned an invalid repair scope or issue: {issue}")


def source_link(ref: dict, directory: Path) -> str:
    path = os.path.relpath(ROOT / ref["source"], directory)
    label = ref["name"].replace("[", r"\[").replace("]", r"\]")
    return f"[{label}]({quote(path)}#L{ref['line']})"


def render_report(directory: Path, state: dict, inventory: dict[int, dict],
                  drafts: dict[int, dict], contexts: dict[int, dict]) -> str:
    doc = [f"# {state['source']}", "", state["overview"], ""]
    for line, target in inventory.items():
        draft, context = drafts[line], contexts[line]
        verdict = current_verdict(state, line, context)
        status = ("Passed informal review" if verdict.get("closes") else
                  "Open issues" if verdict else "Draft awaiting review")
        doc.extend([f"## `{target['name']}`", "",
                    f"{source_link(target, directory)} · {status}", "", draft["statement"], ""])
        refs = context["verified_locations"]
        if any(ref["step"] == 0 for ref in refs):
            doc.extend([", ".join(source_link(ref, directory) for ref in refs if ref["step"] == 0), ""])
        for step, item in enumerate(draft["steps"], 1):
            citations = ", ".join(source_link(ref, directory) for ref in refs if ref["step"] == step)
            marker = f"{step}. "
            indent = " " * len(marker)
            lines = item["text"].strip().splitlines()
            doc.extend([marker + lines[0], *(indent + line if line else "" for line in lines[1:])])
            if citations:
                doc.append(indent + citations)
        doc.append("")
        for obstacle in verdict.get("issues", context["citation_issues"]):
            doc.append(f"- {obstacle['problem']} {obstacle['repair']}")
        doc.append("")
    return "\n".join(doc)


def export_latex(directory: Path, pandoc: str, report: str) -> None:
    result = subprocess.run(
        [pandoc, "--from=markdown-raw_tex-raw_html+tex_math_single_backslash",
         "--to=latex", "--standalone", "--variable=mainfont:DejaVu Serif",
         "--variable=monofont:DejaVu Sans Mono", "--variable=geometry:margin=1in"],
        input=report, capture_output=True, text=True, encoding="utf-8", cwd=directory,
    )
    if result.returncode or not result.stdout.strip():
        raise RuntimeError(f"LaTeX export failed: {result.stderr.strip() or 'empty Pandoc output'}")
    path = directory / "informal.tex"
    temporary = path.with_suffix(".tex.tmp")
    temporary.write_text(result.stdout, encoding="utf-8")
    temporary.replace(path)


def current_verdict(state: dict, line: int, context: dict) -> dict:
    record = state["reviews"].get(str(line), {})
    if record.get("context_sha256") == digest(json_text(context).encode()):
        return record["verdict"]
    return {}


def save(directory: Path, pandoc: str, state: dict, inventory: dict[int, dict],
         drafts: dict[int, dict], contexts: dict[int, dict]) -> None:
    state["entries"] = list(drafts.values())
    state["verified_references"] = {str(line): context["verified_locations"]
                                    for line, context in contexts.items()}
    verdicts = [current_verdict(state, line, context) for line, context in contexts.items()]
    state["status"] = ("review_passed" if all(item.get("closes") for item in verdicts) else
                       "open_issues" if all(verdicts) else "awaiting_review")
    write_json(directory / "run.json", state)
    export_latex(directory, pandoc, render_report(directory, state, inventory, drafts, contexts))


def next_call(directory: Path, name: str) -> Path:
    return next(directory / f"{name}_{i:03}" for i in range(1, 1000000)
                if not (directory / f"{name}_{i:03}").exists())


def run(args: argparse.Namespace, source_path: Path, source: str, inventory: dict[int, dict],
        directory: Path, pandoc: str) -> bool:
    meta = {"schema": SCHEMA, "source": source_path.relative_to(ROOT).as_posix(),
            "source_sha256": digest(source.encode()), "declarations": list(inventory.values())}
    state_path = directory / "run.json"
    draft_schema = "file_informalization_draft.schema.json"
    review_schema = "file_informalization_review.schema.json"
    guide = (PROMPTS / "file_informalization.md").read_text(encoding="utf-8")
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if any(state.get(key) != value for key, value in meta.items()):
            raise ValueError("Saved run does not match this Lean source snapshot")
        drafts = validate_drafts(state, inventory, full=True)
    else:
        state = {**meta, "reviews": {}, "repairs": {}}
        prompt = (f"{guide}\n\nDraft the entire file in one response. Cover every inventoried "
                  "declaration in order, using its exact line and name. Only include entries "
                  "from the inventory. Write a short overview followed by the entries. "
                  "Inspect imported definitions and prerequisite statements as needed.\n\n"
                  f"Inventory:\n{json_text(meta)}\n\nComplete Lean file:\n{source}")
        answer = call_model(prompt, next_call(directory, "draft"), args.model, draft_schema,
                            args.reasoning_effort)
        try:
            drafts = validate_drafts(answer, inventory, full=True)
        except ValueError as error:
            repair_dir = next_call(directory, "draft_repair")
            print(f"{meta['source']}: {error}. Attempting one draft repair.", file=sys.stderr)
            repair_prompt = (
                f"{guide}\n\nCorrect the draft below to satisfy the declaration inventory. "
                "Return the complete draft, including the overview and exactly one entry per "
                "inventoried declaration, in inventory order, with the exact line and name. "
                "Remove entries outside the inventory and duplicates, add missing entries, "
                "and fill required content using the Lean source. Preserve valid draft content "
                "and the overview.\n\n"
                f"Validation error: {error}\n\nInventory:\n{json_text(meta)}\n\n"
                f"Complete Lean file:\n{source}\n\nPrevious draft:\n{json_text(answer)}"
            )
            answer = call_model(repair_prompt, repair_dir, args.model, draft_schema,
                                args.reasoning_effort)
            try:
                drafts = validate_drafts(answer, inventory, full=True)
            except ValueError as repair_error:
                raise ValueError(f"Draft repair failed: {repair_error}. See {repair_dir}") from repair_error
        state["overview"] = answer["overview"]
    cache: dict = {}
    contexts = {line: review_context(source, target, drafts, cache)
                for line, target in inventory.items()}
    if args.export_only:
        export_latex(directory, pandoc, render_report(directory, state, inventory, drafts, contexts))
        return True
    save(directory, pandoc, state, inventory, drafts, contexts)
    if args.draft_only:
        return True

    while True:
        repaired = False
        for line, target in inventory.items():
            context = contexts[line]
            fingerprint = digest(json_text(context).encode())
            record = state["reviews"].get(str(line), {})
            if record.get("context_sha256") != fingerprint:
                review_dir = next_call(directory, f"review_L{line}")
                prompt = (
                    f"Independently review this single declaration with read-only access to {ROOT}. "
                    "Compare its mathematical statement or definition with the exact Lean source "
                    "and active assumptions. For a theorem, assess each step assuming only cited "
                    "prerequisite statements and elementary reasoning. Never inspect or use the "
                    "target theorem's Lean proof, an equivalent proof, or Lean acceptance of the "
                    "target as evidence. You may look up definition bodies and prerequisite "
                    "statements. If an expansion resolves a step, explain why. If an additional "
                    "mathematical argument is needed, state the concrete missing claim and say "
                    "how to repair it. Flag an omitted citation as reference. Flag an inaccurate "
                    "definition explanation as definition and identify its inventory line if it "
                    "is one of the supplied local explanations, otherwise use the target line. "
                    "Use lean_source only for a concrete suspected defect in the Lean source. "
                    "Use step 0 for statements or definitions and one-based proof step numbers. "
                    "Use the target line for all other issues. "
                    "Return closes=true only with zero issues and explain the verdict in summary.\n\n"
                    + json_text(context)
                )
                verdict = call_model(prompt, review_dir, args.review_model, review_schema,
                                     args.reasoning_effort)
                validate_review(verdict, target, context, inventory)
                verdict["issues"].extend(context["citation_issues"])
                verdict["closes"] = not verdict["issues"]
                record = {"context_sha256": fingerprint, "verdict": verdict,
                          "artifact": review_dir.name}
                state["reviews"][str(line)] = record
                save(directory, pandoc, state, inventory, drafts, contexts)
            verdict = record["verdict"]
            count = state["repairs"].get(str(line), 0)
            if (verdict["closes"] or count >= args.max_repairs
                    or any(issue["kind"] == "lean_source" for issue in verdict["issues"])):
                continue
            editable = {line: target}
            editable.update({issue["line"]: inventory[issue["line"]]
                             for issue in verdict["issues"] if issue["kind"] == "definition"})
            prompt = (
                f"{guide}\n\nRepair the concrete review issues below. Return only changed "
                "entries from the editable list. Preserve all other entries. "
                "Use an empty overview. Inspect the Lean file if necessary. "
                "If a cited external definition needs clarification, explain it in the target's "
                "draft and cite its source. Include every named prerequisite you add.\n\n"
                + json_text({"editable": list(editable.values()), "context": context,
                             "drafts": [drafts[i] for i in sorted(editable)], "review": verdict})
            )
            answer = call_model(prompt, next_call(directory, f"repair_L{line}"), args.model,
                                draft_schema, args.reasoning_effort)
            updated = validate_drafts(answer, editable, full=False)
            state["repairs"][str(line)] = count + 1
            if any(drafts[i] != draft for i, draft in updated.items()):
                drafts.update(updated)
                contexts = {i: review_context(source, item, drafts, cache)
                            for i, item in inventory.items()}
                repaired = True
            save(directory, pandoc, state, inventory, drafts, contexts)
        if not repaired:
            return state["status"] == "review_passed"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Lean file under src/")
    parser.add_argument("--run-dir", type=Path, help="Empty output directory or existing run to resume")
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--review-model", default="gpt-6-luna")
    parser.add_argument("--reasoning-effort", default="medium")
    parser.add_argument("--max-repairs", type=int, default=1, help="Total repairs per declaration")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="Print the declaration inventory")
    modes.add_argument("--draft-only", action="store_true", help="Stop after the whole-file draft")
    modes.add_argument("--export-only", action="store_true", help="Export LaTeX from a saved run")
    args = parser.parse_args(argv)
    source_path = args.source.resolve()
    if (args.max_repairs < 0 or not source_path.is_relative_to(ROOT / "src")
            or source_path.suffix != ".lean" or not source_path.is_file()):
        parser.error("Expected a Lean source under src/ and a nonnegative repair budget")
    source = source_path.read_bytes().decode("utf-8")
    relative = source_path.relative_to(ROOT).as_posix()
    inventory = {line: {**item, "source": relative} for line, item in declarations(source).items()}
    if not inventory:
        parser.error("No supported named declarations found")
    if args.dry_run:
        print(json_text(list(inventory.values())))
        return 0
    if args.export_only and not args.run_dir:
        parser.error("--export-only requires an existing --run-dir")
    pandoc = shutil.which("pandoc")
    if pandoc is None:
        parser.error("Pandoc is required to export informal.tex")
    if args.run_dir:
        directory = args.run_dir.resolve()
        if args.export_only:
            if not (directory / "run.json").is_file():
                parser.error("--export-only requires a run directory containing run.json")
        else:
            directory.mkdir(parents=True, exist_ok=True)
    else:
        parent = ROOT / "harness/file_runs"
        parent.mkdir(exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix=f"{source_path.stem}_", dir=parent))
    print(f"Run directory: {directory}", flush=True)
    lock_path = directory / ".file_informalization.lock"
    try:
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not (directory / "run.json").exists() and any(
                path != lock_path
                and not re.fullmatch(r"draft_(?:repair_)?\d+", path.name)
                for path in directory.iterdir()
            ):
                raise ValueError("Output directory must be empty or contain a saved run")
            passed = run(args, source_path, source, inventory, directory, pandoc)
    except (ValueError, OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(directory / "informal.tex")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
