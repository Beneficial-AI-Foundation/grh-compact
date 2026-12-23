"""Generate and review a full informal proof before making a 500-word sketch."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import run_sketch_loop as legacy
    from .allowed_facts import LEAN_NAME, inventory
    from .fact_audit import apply_verdicts as apply_fact_verdicts, prepare as prepare_allowed_facts
    from .proof_repair import failure_kind, repair_request
    from .probe_dependencies import context as probe_context, latest_extract
    from .run_rh_sketch_tree import mathlib_variable_context
except ImportError:
    import run_sketch_loop as legacy
    from allowed_facts import LEAN_NAME, inventory
    from fact_audit import apply_verdicts as apply_fact_verdicts, prepare as prepare_allowed_facts
    from proof_repair import failure_kind, repair_request
    from probe_dependencies import context as probe_context, latest_extract
    from run_rh_sketch_tree import mathlib_variable_context


ROOT = legacy.ROOT
FULL_PROMPT = ROOT / "harness/prompts/full_proof.md"
COMPRESS_PROMPT = ROOT / "harness/prompts/compress_full_proof.md"
FIDELITY_SCHEMA = ROOT / "harness/prompts/compression_review.schema.json"
FULL_BUNDLE_SCHEMA = ROOT / "harness/prompts/full_proof_bundle.schema.json"
MAX_LATEX_REPAIRS = 2


def relative(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def declaration(source_text: str, target: str, line: int | None = None) -> str:
    """Extract the written header; this is not an elaborated Lean type."""
    short = target.rsplit(".", 1)[-1]
    candidates = list(re.finditer(
        r"^\s*(?:@\[[^\]\n]*\]\s*|private\s+|protected\s+|noncomputable\s+)*"
        r"(?:theorem|lemma)\s+([^\s(:]+)", source_text, re.M))
    if line is not None:
        matches = [match for match in candidates
                   if source_text.count("\n", 0, match.start(1)) + 1 == line
                   and match.group(1) in (target, short)]
    else:
        exact = [match for match in candidates if match.group(1) == target]
        matches = exact or [match for match in candidates if match.group(1) == short]
    if not matches:
        raise ValueError(f"cannot locate written declaration for {target}")
    if len(matches) != 1:
        raise ValueError(f"multiple written declarations named {short}; select a unique source")
    match = matches[0]
    marker = source_text.find(":=", match.end())
    if marker < 0:
        raise ValueError(f"cannot locate proof for {target}")
    return source_text[match.start():marker].strip()


def lean_check_evidence(document: str) -> str:
    """Freeze the explicit check material that the blind reviewer can inspect."""
    match = re.search(r"\\section\*?\{Lean checks\}", document)
    if not match:
        return ""
    tail = document[match.end():]
    following = re.search(r"\\section\*?\{", tail)
    return tail[:following.start() if following else None].split(r"\end{document}", 1)[0]


def render_full_bundle(bundle: dict, target: str) -> tuple[str, list[dict]]:
    """Make the facts section from structured data, rejecting malformed premises."""
    if not isinstance(bundle, dict) or set(bundle) != {"proof_tex", "allowed_facts"}:
        raise ValueError("full proof bundle must contain proof_tex and allowed_facts")
    proof, supplied = bundle["proof_tex"], bundle["allowed_facts"]
    if (not isinstance(proof, str) or not isinstance(supplied, list)
            or not proof.lstrip().startswith(r"\documentclass")
            or proof.count(r"\end{document}") != 1
            or re.search(r"\\section\*?\{Allowed facts\}", proof)):
        raise ValueError("proof_tex must be a complete LaTeX document without Allowed facts")
    if re.search(r"\\section\*?\{Lean checks\}", proof):
        raise ValueError("Lean checks cannot justify an informal proof; replace them with mathematics")
    entries = []
    seen = set()
    for fact in supplied:
        if not isinstance(fact, dict) or set(fact) != {"lean_name", "claim"}:
            raise ValueError("each allowed fact needs lean_name and claim")
        name, claim = fact["lean_name"], fact["claim"]
        if (not isinstance(name, str) or not LEAN_NAME.fullmatch(name)
                or name == target or name in seen or not isinstance(claim, str)
                or not claim.strip() or any(token in claim for token in
                                             (r"\item", r"\section", r"\end{document}"))):
            raise ValueError(f"invalid allowed fact: {name}")
        seen.add(name)
        entries.append(r"\item \textbf{theorem:} \texttt{\detokenize{" + name +
                       "}}" + r"\par" + "\n\n" + claim.strip())
    section = r"\section*{Allowed facts}" + "\n"
    if entries:
        section += r"\begin{itemize}" + "\n" + "\n".join(entries) + "\n" + r"\end{itemize}" + "\n"
    document = proof.replace(r"\end{document}", section + r"\end{document}")
    facts = inventory(document, target)
    if len(facts) != len(entries) or any(f["kind"] != "theorem" for f in facts):
        raise ValueError("rendered Allowed facts do not match the supplied manifest")
    return document, facts


def update_resume_prompts(run: dict, prompts: dict[str, str]) -> bool:
    """Allow revised proof rules for unfinished runs and compression rules before compression."""
    saved = run.get("prompt_sha256")
    if saved == prompts:
        return True
    if (isinstance(saved, dict) and saved.get("full") == prompts["full"]
            and run.get("full_proof_status") == "review_passed"
            and not run.get("compression_attempts")):
        run.setdefault("prompt_history", []).append(saved)
        run["prompt_sha256"] = prompts
        return True
    if (isinstance(saved, dict) and run.get("full_proof_status") == "unresolved"
            and not run.get("compression_attempts")
            and saved.get("compress") == prompts["compress"]):
        run.setdefault("prompt_history", []).append(saved)
        run["prompt_sha256"] = prompts
        return True
    return False


def fidelity_review(full: Path, sketch: Path, goal: str, output: Path,
                    model: str | None) -> dict:
    """Use a fresh tool-free reviewer and retain the complete event audit."""
    prompt = ("Independently check whether the 500-word sketch is faithful to the "
              "reviewed full proof. Use only the two frozen documents and exact goal below. "
              "Do not call tools or read files. Check every sketch assertion against the "
              "full proof, including named dependencies and definition interpretations. "
              "A statement absent from the full proof is unsupported. For each issue, "
              "give a corresponding repair_suggestions entry in the same order, naming "
              "the text to change and the correction or missing support. Do not invent "
              "a proof or silently change the goal. Use empty arrays if there are no issues.\n\n"
              f"Exact written goal:\n{goal}\n\nFull proof:\n```tex\n"
              f"{full.read_text(encoding='utf-8')}```\n\n"
              f"Compressed sketch:\n```tex\n{sketch.read_text(encoding='utf-8')}```\n")
    (output / "input.txt").write_text(prompt, encoding="utf-8")
    answer = output / "answer.json"
    with tempfile.TemporaryDirectory(prefix="compression-review-") as workdir:
        command = ["codex", "exec", "--ephemeral", "--ignore-user-config",
                   "--skip-git-repo-check", "--sandbox", "read-only", "--cd", workdir,
                   "--json", "--output-schema", str(FIDELITY_SCHEMA),
                   "--output-last-message", str(answer)]
        command += ["--model", model or "gpt-6-luna"]
        result = subprocess.run([*command, "-"], input=prompt, text=True,
                                capture_output=True, cwd=workdir)
    (output / "events.jsonl").write_text(result.stdout, encoding="utf-8")
    (output / "stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode or not answer.is_file():
        raise RuntimeError(f"compression reviewer failed; inspect {output}")
    events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if (not any(e.get("type") == "turn.completed" for e in events)
            or any(e.get("type") in ("turn.failed", "error") for e in events)
            or any(e.get("item", {}).get("type") not in ("agent_message", "reasoning")
                   for e in events if e.get("type", "").startswith("item."))):
        raise RuntimeError(f"compression reviewer used tools or failed; inspect {output}")
    verdict = json.loads(answer.read_text(encoding="utf-8"))
    if not all(isinstance(verdict.get(key), bool)
               for key in ("faithful", "all_claims_supported", "goal_preserved")):
        raise ValueError("incomplete compression review")
    if (not isinstance(verdict.get("issues"), list)
            or not isinstance(verdict.get("repair_suggestions"), list)
            or len(verdict["issues"]) != len(verdict["repair_suggestions"])
            or any(not isinstance(issue, str) or not issue.strip()
                   for issue in verdict["issues"])
            or any(not isinstance(suggestion, str) or not suggestion.strip()
                   for suggestion in verdict["repair_suggestions"])
            or (not all(verdict[key] for key in
                        ("faithful", "all_claims_supported", "goal_preserved"))
                and not verdict["issues"])):
        raise ValueError("compression review must pair each issue with a repair suggestion")
    return verdict


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--declaration-line", type=int,
                        help="source line of the target declaration, checked against its name")
    parser.add_argument("--max-rounds", type=int, default=3,
                        help="full-proof revisions per goal")
    parser.add_argument("--max-gap-expansions", type=int, default=4)
    parser.add_argument("--max-compression-rounds", type=int, default=2)
    parser.add_argument("--max-depth", type=int, default=4)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", choices=("low", "medium", "high", "xhigh", "max", "ultra"),
                        default="medium", help="generator reasoning effort, independent of --model")
    parser.add_argument("--overall-model")
    parser.add_argument("--resume-run", type=Path)
    parser.add_argument("--repair-bundle", type=Path,
                        help="use a prepared structured bundle for the first new proof attempt")
    parser.add_argument("--probe-extract", type=Path,
                        help="probe-lean extract; defaults to the newest local GRH extract")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--proof-only", action="store_true",
                        help="stop after full informal-proof review; skip gap expansion and compression")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if min(args.max_rounds, args.max_compression_rounds) < 1 or args.max_gap_expansions < 0:
        parser.error("proof and compression budgets must be positive; gap budget cannot be negative")
    if args.max_depth < 0:
        parser.error("--max-depth must be nonnegative")
    if args.repair_bundle and not args.resume_run:
        parser.error("--repair-bundle requires --resume-run")
    if args.proof_only:
        args.max_gap_expansions = 0
    source = args.source.resolve()
    source_bytes = source.read_bytes()
    source_hash = legacy.digest(source_bytes)
    source_text = source_bytes.decode("utf-8")
    goal = declaration(source_text, args.target, args.declaration_line)
    probe_path = args.probe_extract.resolve() if args.probe_extract else latest_extract(ROOT)
    if args.probe_extract and not probe_path.is_file():
        parser.error(f"probe extract does not exist: {probe_path}")
    current_commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                    capture_output=True, text=True, check=False).stdout.strip()
    dependency_context, probe_record = (
        probe_context(probe_path, source_text, args.target, args.declaration_line,
                      current_commit) if probe_path else ("", None))
    goal_line = args.declaration_line
    if goal_line is None:
        position = source_text.find(goal)
        if position >= 0:
            goal_line = source_text.count("\n", 0, position) + 1
    if goal_line is not None:
        try:
            ambient = mathlib_variable_context(relative(source), goal_line)
        except FileNotFoundError:
            ambient = ""
        if ambient:
            goal = f"Ambient Lean variables and instances:\n{ambient}\n\n{goal}"
    prompts = {"full": legacy.digest(FULL_PROMPT.read_bytes()),
               "compress": legacy.digest(COMPRESS_PROMPT.read_bytes())}
    if args.dry_run:
        print(f"Target: {args.target}\nSource: {source}\nSHA-256: {source_hash}")
        print(f"Full proof revisions: {args.max_rounds}; gap expansions: "
              f"{args.max_gap_expansions}; compression rounds: {args.max_compression_rounds}")
        if probe_record:
            print(f"Probe: {probe_record['path']} (target found: {probe_record['target_found']})")
        return
    slug = re.sub(r"[^A-Za-z0-9]+", "_", args.target).strip("_")
    if args.resume_run:
        run_path = args.resume_run.resolve()
        run = json.loads(run_path.read_text(encoding="utf-8"))
        if (run.get("schema") != "full-proof-first/v1" or run.get("target") != args.target
                or run.get("source_sha256") != source_hash
                or not update_resume_prompts(run, prompts)):
            parser.error("saved full-proof run does not match target, source, or prompts")
        prior_probe = run.get("probe_extract")
        if prior_probe and (probe_record is None or
                            prior_probe["sha256"] != probe_record["sha256"]):
            parser.error("saved probe extract differs from the current extract")
        if not prior_probe and probe_record:
            run["probe_extract"] = probe_record
        run_dir = run_path.parent
        if run.get("status") == "local_informal_passed":
            print(f"Already passed: {run_path}")
            return
    else:
        if not args.force:
            for prior in sorted((ROOT / "harness/runs").glob(f"{slug}_*/run.json"), reverse=True):
                saved = json.loads(prior.read_text(encoding="utf-8"))
                if (saved.get("schema") == "full-proof-first/v1" and
                        saved.get("source_sha256") == source_hash and
                        saved.get("prompt_sha256") == prompts and
                        saved.get("status") == "local_informal_passed"):
                    print(f"Already passed: {prior}")
                    return
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_dir = ROOT / "harness/runs" / f"{slug}_{stamp}"
        run_dir.mkdir(parents=True, exist_ok=False)
        run_path = run_dir / "run.json"
        run = {"schema": "full-proof-first/v1", "target": args.target,
               "source": relative(source), "source_sha256": source_hash,
               "prompt_sha256": prompts, "written_declaration": goal,
               "proof_attempts": [], "gap_expansions": [], "compression_attempts": [],
               "full_proof_status": "pending", "sketch_status": "pending",
               "status": "running"}
        if probe_record:
            run["probe_extract"] = probe_record

    def save() -> None:
        legacy.write_json(run_path, run)

    def check_source() -> None:
        if legacy.digest(source.read_bytes()) != source_hash:
            raise RuntimeError("source changed during run")

    def solve(current_goal: str, depth: int, parent_gap: int | None = None,
              parent_proof: str = "") -> tuple[bool, Path | None, str]:
        local_attempts = 0
        feedback = ""
        if parent_gap is None:
            previous = next((item for item in reversed(run["proof_attempts"])
                             if item.get("parent_gap") is None and item.get("status") in
                             ("invalid_full_proof", "full_proof_review_failed",
                              "rechecking_allowed_facts")), None)
            if previous:
                feedback = repair_request(previous, ROOT)
        abandoned = (run["proof_attempts"][run["proof_attempts"].index(previous) + 1:]
                     if previous is not None else [])
        retry_fact_audit = (args.resume_run is not None and previous is not None
                            and all(item.get("status") == "generating" and
                                    not item.get("full_proof_bundle") for item in abandoned)
                            and failure_kind(previous) == "fact_audit"
                            and all(previous.get(key) for key in (
                                "full_proof_bundle", "full_proof_bundle_sha256",
                                "full_proof", "full_proof_sha256"))) if parent_gap is None else False
        while local_attempts < args.max_rounds or retry_fact_audit:
            blind = parent_gap is not None and local_attempts == 0
            if retry_fact_audit:
                retry_fact_audit = False
                item = previous
                attempt_dir = run_dir / f"proof_{item['number']:02d}"
                bundle_path = ROOT / item["full_proof_bundle"]
                proof_path = ROOT / item["full_proof"]
                if (legacy.digest(bundle_path.read_bytes()) != item["full_proof_bundle_sha256"]
                        or legacy.digest(proof_path.read_bytes()) != item["full_proof_sha256"]):
                    raise RuntimeError("saved full proof differs from frozen hash")
                document, facts = render_full_bundle(
                    json.loads(bundle_path.read_text(encoding="utf-8")), args.target)
                if document.rstrip() != proof_path.read_text(encoding="utf-8").rstrip():
                    raise RuntimeError("saved full proof differs from structured bundle")
                audit_dir = attempt_dir / f"fact_audit_retry_{1 + len(list(attempt_dir.glob('fact_audit_retry_*'))):02d}"
                item["status"] = "rechecking_allowed_facts"
                save()
                print(f"[{args.target} proof {item['number']}] rechecking allowed facts", flush=True)
            else:
                local_attempts += 1
                number = len(run["proof_attempts"]) + 1
                attempt_dir = run_dir / f"proof_{number:02d}"
                attempt_dir.mkdir()
                audit_dir = attempt_dir / "fact_audit"
                blind = parent_gap is not None and local_attempts == 1
                instructions = FULL_PROMPT.read_text(encoding="utf-8")
                if blind:
                    prompt = (instructions + "\nDo not read files or call tools. Prove the exact "
                              "child goal using only the frozen parent proof and its allowed facts. "
                              "Other parent Gaps are not premises.\n"
                              f"Exact child goal: {current_goal}\nParent proof:\n"
                              f"```tex\n{parent_proof}\n```\n")
                else:
                    prompt = (instructions + f"\nTarget: {args.target}\nExact written declaration: "
                              f"{goal}\nCurrent goal: {current_goal}\nSource file: {source}\n"
                              f"Source SHA-256: {source_hash}\n"
                              f"Complete source:\n```lean\n{source_text}\n```\n")
                    if dependency_context:
                        prompt += "\n" + dependency_context + "\n"
                    if parent_gap is not None:
                        prompt += (f"\nProve exactly Gap {parent_gap}; do not assume other "
                                   f"parent gaps.\nParent proof:\n```tex\n{parent_proof}\n```\n")
                if feedback:
                    prompt += f"\nRepair these concrete review failures:\n{feedback}\n"
                (attempt_dir / "generator_input.txt").write_text(prompt, encoding="utf-8")
                manual_repair = args.repair_bundle is not None and parent_gap is None and local_attempts == 1
                item = {"number": number, "parent_gap": parent_gap, "depth": depth,
                        "goal": current_goal, "mode": "manual_repair" if manual_repair else
                        "blind" if blind else "source_aware",
                        "status": "generating"}
                run["proof_attempts"].append(item)
                save()
                if manual_repair:
                    print(f"[{args.target} proof {number}] checking prepared repair bundle", flush=True)
                    raw_bundle = args.repair_bundle.read_text(encoding="utf-8")
                else:
                    print(f"[{args.target} proof {number}] generating full proof", flush=True)
                    raw_bundle = legacy.codex_generate(
                        prompt, attempt_dir, args.model, blind=blind,
                        **({} if args.reasoning_effort == "medium" else
                           {"reasoning_effort": args.reasoning_effort}),
                        source=source if blind else None, output_schema=FULL_BUNDLE_SCHEMA)
                check_source()
                bundle_path = attempt_dir / "full_proof_bundle.json"
                bundle_path.write_text(raw_bundle.rstrip() + "\n", encoding="utf-8")
                item["full_proof_bundle"] = relative(bundle_path)
                item["full_proof_bundle_sha256"] = legacy.digest(bundle_path.read_bytes())
                try:
                    bundle = json.loads(raw_bundle)
                    document, facts = render_full_bundle(bundle, args.target)
                except (ValueError, json.JSONDecodeError) as exc:
                    item.update(status="invalid_full_proof", issue=str(exc))
                    item["repair_kind"] = failure_kind(item)
                    save()
                    feedback = repair_request(item, ROOT)
                    continue
                proof_path = attempt_dir / "full_proof.tex"
                proof_path.write_text(document.rstrip() + "\n", encoding="utf-8")
                checks_path = attempt_dir / "lean_check_evidence.txt"
                checks_path.write_text(lean_check_evidence(document), encoding="utf-8")
                item["full_proof"] = relative(proof_path)
                item["full_proof_sha256"] = legacy.digest(proof_path.read_bytes())
                item["lean_check_evidence"] = relative(checks_path)
                item["lean_check_evidence_sha256"] = legacy.digest(checks_path.read_bytes())
            try:
                numbers, words = legacy.validate_sketch(document, proof_path,
                                                         full_proof=True)
                try:
                    legacy.compile_sketch(proof_path)
                except ValueError as compile_error:
                    if not str(compile_error).startswith("LaTeX compilation failed"):
                        raise
                    item["latex_repairs"] = []
                    last_error = compile_error
                    repair_source_bundle = bundle_path
                    repair_source_proof = proof_path
                    for repair_number in range(1, MAX_LATEX_REPAIRS + 1):
                        repair_dir = attempt_dir / f"latex_repair_{1 + len(list(attempt_dir.glob('latex_repair_*'))):02d}"
                        repair_dir.mkdir()
                        log_path = repair_source_proof.with_suffix(".log")
                        log_tail = (log_path.read_text(encoding="utf-8", errors="replace")[-6000:]
                                    if log_path.is_file() else str(last_error))
                        repair_prompt = (
                            "Repair only LaTeX syntax so this full proof compiles with pdflatex. "
                            "Preserve the mathematical argument and every allowed fact name and claim; "
                            "only syntax escaping within a claim may change. "
                            "Preserve the target. Return the complete JSON bundle with proof_tex and "
                            "allowed_facts. Do not review the mathematics or add premises. "
                            "The harness will compile the result before any fact or proof review.\n\n"
                            f"Compiler failure:\n{last_error}\n\nLaTeX log tail:\n{log_tail}\n\n"
                            "Original allowed facts (keep names and order):\n" +
                            json.dumps(json.loads(bundle_path.read_text(encoding="utf-8"))[
                                "allowed_facts"], ensure_ascii=False) + "\n\n" +
                            f"Bundle to repair:\n{repair_source_bundle.read_text(encoding='utf-8')}")
                        (repair_dir / "generator_input.txt").write_text(
                            repair_prompt, encoding="utf-8")
                        repair_record = {"number": repair_number, "status": "generating"}
                        item["latex_repairs"].append(repair_record)
                        save()
                        repaired_raw = legacy.codex_generate(
                            repair_prompt, repair_dir, args.model, blind=blind,
                            **({} if args.reasoning_effort == "medium" else
                               {"reasoning_effort": args.reasoning_effort}),
                            source=source if blind else None, output_schema=FULL_BUNDLE_SCHEMA)
                        repaired_bundle_path = repair_dir / "full_proof_bundle.json"
                        repaired_bundle_path.write_text(repaired_raw.rstrip() + "\n",
                                                        encoding="utf-8")
                        repair_record["full_proof_bundle"] = relative(repaired_bundle_path)
                        repair_record["full_proof_bundle_sha256"] = legacy.digest(
                            repaired_bundle_path.read_bytes())
                        repair_source_bundle = repaired_bundle_path
                        try:
                            repaired_bundle = json.loads(repaired_raw)
                            original_facts = json.loads(
                                bundle_path.read_text(encoding="utf-8"))["allowed_facts"]
                            repaired_facts_manifest = repaired_bundle.get("allowed_facts")
                            if (not isinstance(repaired_facts_manifest, list)
                                    or len(repaired_facts_manifest) != len(original_facts)
                                    or any(not isinstance(fact, dict)
                                           or fact.get("lean_name") != original["lean_name"]
                                           for fact, original in zip(repaired_facts_manifest,
                                                                     original_facts))):
                                raise ValueError("LaTeX repair changed allowed fact names")
                            repaired_document, repaired_facts = render_full_bundle(
                                repaired_bundle, args.target)
                            repaired_proof_path = repair_dir / "full_proof.tex"
                            repaired_proof_path.write_text(repaired_document.rstrip() + "\n",
                                                           encoding="utf-8")
                            repair_source_proof = repaired_proof_path
                            repaired_numbers, repaired_words = legacy.validate_sketch(
                                repaired_document, repaired_proof_path, full_proof=True)
                            legacy.compile_sketch(repaired_proof_path)
                        except (ValueError, json.JSONDecodeError, AttributeError) as exc:
                            last_error = exc
                            repair_record.update(status="failed", issue=str(exc))
                            save()
                            continue
                        repair_record.update(
                            status="compiled", full_proof=relative(repaired_proof_path),
                            full_proof_sha256=legacy.digest(repaired_proof_path.read_bytes()))
                        bundle_path, proof_path = repaired_bundle_path, repaired_proof_path
                        document, facts = repaired_document, repaired_facts
                        numbers, words = repaired_numbers, repaired_words
                        item.update(full_proof_bundle=relative(bundle_path),
                                    full_proof_bundle_sha256=legacy.digest(bundle_path.read_bytes()),
                                    full_proof=relative(proof_path),
                                    full_proof_sha256=legacy.digest(proof_path.read_bytes()))
                        save()
                        break
                    else:
                        raise ValueError(f"LaTeX repair exhausted: {last_error}")
                facts, fact_issue = prepare_allowed_facts(facts, args.target, audit_dir)
                item.update(gap_numbers=numbers, word_count=words, allowed_facts=facts,
                            fact_audit=relative(audit_dir))
                if fact_issue:
                    raise ValueError(f"Allowed facts audit failed: {fact_issue}")
            except ValueError as exc:
                item.update(status="invalid_full_proof", issue=str(exc))
                item["repair_kind"] = failure_kind(item)
                save()
                feedback = repair_request(item, ROOT)
                continue
            metadata = {"schema": "informal-proof-sketch/v6", "target": current_goal,
                        "source_file": relative(source), "source_sha256": source_hash,
                        "format": "latex", "sketch_sha256": item["full_proof_sha256"],
                        "gap_count": len(numbers), "gap_numbers": numbers,
                        "allowed_facts": facts, "fact_audit_status": "pending_combined",
                        "word_count": words, "pdf_compiled": True,
                        "review_status": "draft_not_reviewed"}
            legacy.write_json(proof_path.with_suffix(".json"), metadata)
            fact_input = attempt_dir / "review_facts.json"
            legacy.write_json(fact_input, [{"lean_name": f.get("lean_name") or "background:basic",
                                            "kind": f["kind"], "claim": f["claim"],
                                            "source": f.get("source"), "line": f.get("line"),
                                            "lean_declaration": f.get("lean_declaration"),
                                            "scope_variables": f.get("scope_variables")}
                                           for f in facts])
            evidence = attempt_dir / "review_context.txt"
            evidence.write_text(f"Exact written Lean declaration:\n{current_goal}\n"
                                "Assess the mathematical argument independently of fact accuracy. "
                                "Read-only Lean checks may clarify prerequisite types only. "
                                "A Lean check of the target or an equivalent statement is not "
                                "evidence for a mathematical step.\n",
                                encoding="utf-8")
            proved: dict[int, str] = {}
            retried_locations = False
            while True:
                review_dir = attempt_dir / f"review_{1 + len(list(attempt_dir.glob('review_*'))):02d}"
                review_dir.mkdir()
                child_file = None
                if proved:
                    child_file = review_dir / "proved_children.txt"
                    child_file.write_text("\n\n".join(
                        f"Gap {n} independently proved:\n{proof}"
                        for n, proof in sorted(proved.items())), encoding="utf-8")
                verdict = legacy.review_sketch(proof_path, review_dir, numbers,
                                               evidence, child_file, fact_input)
                legacy.write_json(review_dir / "verdict.json", verdict)
                item["review"] = verdict["review_dir"]
                item["review_mode"] = verdict.get("review_mode", "source_assisted")
                item["review_audit"] = verdict.get("review_audit")
                item["review_tool_events"] = verdict.get("tool_events")
                item["source_lookups"] = verdict.get("source_lookups", [])
                item["review_sha256"] = legacy.digest(
                    (review_dir / "verdict.json").read_bytes())
                item["argument_review"] = {
                    "conditional_argument_closes": verdict["conditional_argument_closes"],
                    "full_argument_closes": verdict["full_argument_closes"],
                    "issues": verdict.get("issues", [])}
                facts_ok, facts, fact_issue = apply_fact_verdicts(
                    facts, verdict["fact_verdicts"], audit_dir)
                item["allowed_facts"] = facts
                item["fact_audit_status"] = "passed" if facts_ok else "failed"
                metadata["allowed_facts"] = facts
                metadata["fact_audit_status"] = "passed" if facts_ok else "failed"
                legacy.write_json(proof_path.with_suffix(".json"), metadata)
                if not facts_ok:
                    failed_facts = [fact for fact in facts
                                    if fact["claim_match_status"] != "informally_entailed"]
                    if (not retried_locations and failed_facts
                            and all(fact.get("location_error") for fact in failed_facts)):
                        retried_locations = True
                        retry_number = 1 + len(list(attempt_dir.glob("fact_audit_retry_*")))
                        audit_dir = attempt_dir / f"fact_audit_retry_{retry_number:02d}"
                        audit_dir.mkdir()
                        item["fact_audit"] = relative(audit_dir)
                        retry_evidence = audit_dir / "review_context.txt"
                        retry_evidence.write_text(
                            evidence.read_text(encoding="utf-8")
                            + "\nRecheck the same frozen proof. The previous fact review returned "
                            "invalid source locations. Resolve these declarations and verify their "
                            f"exact types before returning new verdicts:\n{fact_issue}\n",
                            encoding="utf-8")
                        evidence = retry_evidence
                        save()
                        continue
                    item.update(status="invalid_full_proof",
                                issue=f"Allowed facts audit failed: {fact_issue}",
                                unresolved_obligations=verdict.get("issues", []),
                                repair_suggestions=verdict.get("repair_suggestions", []),
                                repair_kind="fact_audit")
                    save()
                    feedback = repair_request(item, ROOT)
                    break
                if (verdict["full_argument_closes"] and
                        verdict["conditional_argument_closes"] and
                        all(v["status"] == "proved informally"
                            or v["number"] in proved for v in verdict["gap_reviews"])):
                    item["status"] = "full_proof_review_passed"
                    metadata["review_status"] = "local_informal_passed"
                    metadata["review_record"] = verdict["review_dir"]
                    metadata["review_mode"] = item["review_mode"]
                    legacy.write_json(proof_path.with_suffix(".json"), metadata)
                    save()
                    return True, proof_path, verdict["full_argument"]
                failed = [v["number"] for v in verdict["gap_reviews"]
                          if v["status"] != "proved informally" and v["number"] not in proved]
                needs_restatement = any(
                    issue.lower().startswith(("statement inaccurate:",
                                              "display evidence insufficient:"))
                    for issue in verdict.get("issues", []))
                if (not verdict["conditional_argument_closes"] or not failed
                        or needs_restatement
                        or depth >= args.max_depth
                        or len(run["gap_expansions"]) >= args.max_gap_expansions):
                    item["status"] = "full_proof_review_failed"
                    item["unresolved_obligations"] = verdict.get("issues", []) + [
                        f"Gap {n}: {legacy.gap_text(document, n)}" for n in failed]
                    item["repair_suggestions"] = verdict.get("repair_suggestions", [])
                    item["repair_kind"] = failure_kind(item)
                    save()
                    feedback = repair_request(item, ROOT)
                    break
                selected = failed[0]
                child_goal = f"Gap {selected}: {legacy.gap_text(document, selected)}"
                expansion = {"parent_proof": relative(proof_path), "gap_number": selected,
                             "goal": child_goal, "status": "running"}
                run["gap_expansions"].append(expansion)
                save()
                child_ok, child_path, child_argument = solve(child_goal, depth + 1,
                                                             selected, document)
                expansion.update(status="passed" if child_ok else "unresolved",
                                 child_proof=relative(child_path) if child_path else None)
                save()
                if not child_ok:
                    feedback = f"Child goal remains unproved: {child_goal}\n{child_argument}"
                    break
                proved[selected] = child_argument
                item["proved_child_goals"] = proved
                save()
        return False, None, feedback

    try:
        save()
        passed_attempt = next((item for item in reversed(run["proof_attempts"])
                               if item.get("parent_gap") is None and
                               item.get("status") == "full_proof_review_passed"), None)
        if passed_attempt:
            full_path = ROOT / passed_attempt["full_proof"]
            if legacy.digest(full_path.read_bytes()) != passed_attempt["full_proof_sha256"]:
                raise RuntimeError("saved full proof differs from frozen hash")
        else:
            ok, full_path, _ = solve(goal, 0)
            if not ok or full_path is None:
                run["status"] = "proof_budget_exhausted"
                run["full_proof_status"] = "unresolved"
                run["unresolved_obligations"] = [
                    obligation for item in run["proof_attempts"]
                    for obligation in (item.get("unresolved_obligations", [])
                                       or ([item["issue"]] if item.get("issue") else []))]
                run["repair_suggestions"] = [
                    suggestion for item in run["proof_attempts"]
                    for suggestion in item.get("repair_suggestions", [])]
                return
        run["full_proof_status"] = "review_passed"
        run["full_proof"] = relative(full_path)
        run["full_proof_sha256"] = legacy.digest(full_path.read_bytes())
        run.pop("repair_suggestions", None)
        save()
        if args.proof_only:
            run["status"] = "full_proof_review_passed"
            return
        full_text = full_path.read_text(encoding="utf-8")
        if (not legacy.gap_numbers(full_text)
                and legacy.word_count(full_text, full_path) <= 500):
            run["sketch"] = relative(full_path)
            run["sketch_status"] = "full_proof_reused"
            run["status"] = "local_informal_passed"
            save()
            return
        for index in range(len(run["compression_attempts"]), args.max_compression_rounds):
            compress_dir = run_dir / f"compression_{index + 1:02d}"
            compress_dir.mkdir()
            sketch_path = compress_dir / "sketch.tex"
            link = Path(os.path.relpath(full_path, compress_dir)).as_posix()
            prompt = (COMPRESS_PROMPT.read_text(encoding="utf-8")
                      .replace("PATH", link) + f"\nExact goal:\n{goal}\n"
                      f"Full proof SHA-256: {run['full_proof_sha256']}\n"
                      f"Reviewed full proof:\n```tex\n{full_path.read_text(encoding='utf-8')}```\n")
            if run["compression_attempts"]:
                prompt += "\nPrevious compression issues:\n" + json.dumps(
                    run["compression_attempts"][-1].get("issues", []), ensure_ascii=False)
                prompt += "\nSuggested repairs:\n" + json.dumps(
                    run["compression_attempts"][-1].get("repair_suggestions", []),
                    ensure_ascii=False)
            (compress_dir / "generator_input.txt").write_text(prompt, encoding="utf-8")
            item = {"number": index + 1, "status": "generating"}
            run["compression_attempts"].append(item)
            save()
            sketch = legacy.codex_generate(prompt, compress_dir, args.model,
                                           **({} if args.reasoning_effort == "medium" else
                                              {"reasoning_effort": args.reasoning_effort}))
            check_source()
            sketch_path.write_text(sketch.rstrip() + "\n", encoding="utf-8")
            item.update(sketch=relative(sketch_path),
                        sketch_sha256=legacy.digest(sketch_path.read_bytes()),
                        full_proof_sha256=run["full_proof_sha256"])
            try:
                gaps, words = legacy.validate_sketch(sketch, sketch_path,
                                                     allow_no_gaps=True)
                if gaps:
                    raise ValueError("compressed sketch has unresolved gaps")
                if f"run:{link}" not in sketch:
                    raise ValueError("compressed sketch lacks full-proof link")
                full_facts = inventory(full_path.read_text(encoding="utf-8"), args.target)
                compressed_facts = inventory(sketch, args.target)
                full_names = {fact.get("lean_name") for fact in full_facts}
                compressed_names = {fact.get("lean_name") for fact in compressed_facts}
                if full_names != compressed_names:
                    raise ValueError("compressed sketch changed the named Allowed facts")
                legacy.compile_sketch(sketch_path)
                item["word_count"] = words
            except ValueError as exc:
                item.update(status="invalid_compression", issues=[str(exc)])
                save()
                continue
            review_dir = compress_dir / "fidelity_review"
            review_dir.mkdir()
            verdict = fidelity_review(full_path, sketch_path, goal, review_dir,
                                      args.overall_model)
            item.update(fidelity_review=relative(review_dir / "answer.json"),
                        fidelity_sha256=legacy.digest((review_dir / "answer.json").read_bytes()),
                        issues=verdict["issues"],
                        repair_suggestions=verdict.get("repair_suggestions", []))
            if all(verdict[key] for key in
                   ("faithful", "all_claims_supported", "goal_preserved")):
                item["status"] = "faithful_compression_passed"
                run["sketch_status"] = "faithful_format_passed"
                run["sketch"] = relative(sketch_path)
                run["status"] = "local_informal_passed"
                run.pop("repair_suggestions", None)
                save()
                break
            item["status"] = "fidelity_review_failed"
            save()
        else:
            run["sketch_status"] = "unresolved"
            run["status"] = "compression_budget_exhausted"
            run["unresolved_obligations"] = [
                issue for item in run["compression_attempts"]
                for issue in item.get("issues", [])]
            run["repair_suggestions"] = [
                suggestion for item in run["compression_attempts"]
                for suggestion in item.get("repair_suggestions", [])]
    except Exception as exc:
        run["status"] = "error"
        run["error"] = str(exc)
        raise
    finally:
        save()
        print(f"Run: {run_dir}\nStatus: {run['status']}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
