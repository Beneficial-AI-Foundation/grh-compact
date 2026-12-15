#!/usr/bin/env python3
"""Generate, review, and revise an informal proof sketch for one Lean theorem."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path

try:
    from .allowed_facts import inventory
    from .fact_audit import audit as audit_allowed_facts
except ImportError:
    from allowed_facts import inventory
    from fact_audit import audit as audit_allowed_facts


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "src/Development/AbelianVarietyTheory/Proofs/TwistedOperators/MemKerPD.lean"
DEFAULT_TARGET = "GlobalTheory.SquareAgree.mem_kerPD"
SUMMARIZER = ROOT / "harness/prompts/latex_sketch_summarizer.md"
REVIEWER = ROOT / "harness/run_account_informal_review.sh"
OVERALL_PROMPT = ROOT / "harness/prompts/overall_decision.md"
OVERALL_SCHEMA = ROOT / "harness/prompts/overall_decision.schema.json"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def word_count(sketch: str, path: Path) -> int:
    if shutil.which("texcount"):
        result = subprocess.run(
            ["texcount", "-1", "-sum", str(path)], capture_output=True, text=True, check=True
        )
        return int(result.stdout.strip().splitlines()[-1])
    # Conservative fallback when texcount is unavailable: count every Latin word.
    return len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", sketch))


def gap_numbers(sketch: str) -> list[int]:
    matches = [
        (match.start(), int(match.group(1)))
        for pattern in (
            r"\\paragraph\{Gap (\d+)\.\}",
            r"\\item\[\\textbf\{Gap (\d+)\.\}\]",
        )
        for match in re.finditer(pattern, sketch)
    ]
    return [number for _, number in sorted(matches)]


def validate_sketch(sketch: str, path: Path, first_gap: int = 1,
                    allow_no_gaps: bool = False,
                    full_proof: bool = False) -> tuple[list[int], int]:
    if "```" in sketch or not sketch.lstrip().startswith("\\documentclass"):
        raise ValueError("expected bare, complete LaTeX source")
    if "\\end{document}" not in sketch:
        raise ValueError("missing end of LaTeX document")
    headings = ("Main line", "Allowed facts") if allow_no_gaps or full_proof else (
        "Main line", "Gaps to prove independently", "Allowed facts")
    for heading in headings:
        if heading not in sketch:
            raise ValueError(f"missing section: {heading}")
    gaps = gap_numbers(sketch)
    if allow_no_gaps and gaps:
        raise ValueError(f"blind proof must contain no numbered gaps; found {gaps}")
    if (not gaps and not (allow_no_gaps or full_proof)) or gaps != list(range(first_gap, first_gap + len(gaps))):
        raise ValueError(f"gaps must be numbered consecutively from {first_gap}; found {gaps}")
    words = word_count(sketch, path)
    if words > 500 and not full_proof:
        raise ValueError(f"sketch has {words} words; limit is 500")
    return gaps, words


def gap_text(sketch: str, number: int) -> str:
    marker = re.search(
        rf"(?:\\paragraph\{{Gap {number}\.\}}|\\item\[\\textbf\{{Gap {number}\.\}}\])",
        sketch,
    )
    if marker is None:
        raise ValueError(f"Gap {number} is absent from the frozen sketch")
    tail = sketch[marker.end():]
    end = re.search(r"\\paragraph\{Gap \d+\.\}|\\item\[\\textbf\{Gap \d+\.\}\]|\\end\{enumerate\}|\\section\*?\{Allowed facts\}", tail)
    return tail[:end.start() if end else None].strip()


def compile_sketch(path: Path) -> None:
    path = path.resolve()
    if not shutil.which("pdflatex"):
        raise ValueError("pdflatex is required to verify a compilable sketch")
    result = subprocess.run(
        ["pdflatex", "-no-shell-escape", "-halt-on-error", "-interaction=batchmode",
         "-output-directory", str(path.parent), str(path)],
        capture_output=True, text=True, cwd=path.parent,
    )
    if result.returncode or not path.with_suffix(".pdf").is_file():
        raise ValueError(f"LaTeX compilation failed; inspect {path.with_suffix('.log')}")


def codex_generate(prompt: str, round_dir: Path, model: str | None,
                   blind: bool = False, source: Path | None = None,
                   output_schema: Path | None = None,
                   reasoning_effort: str = "medium") -> str:
    if blind and (not shutil.which("bwrap") or source is None):
        raise RuntimeError("blind gap generation requires bwrap and the Lean source path")
    workspace = tempfile.TemporaryDirectory(prefix="blind-gap-") if blind else nullcontext(str(ROOT))
    with workspace as workdir:
        workdir = Path(workdir)
        if blind:
            auth = Path.home() / ".codex" / "auth.json"
            if not auth.is_file():
                raise RuntimeError("blind gap generation requires Codex account authentication")
            isolated_home = workdir / ".codex"
            isolated_home.mkdir()
            shutil.copy2(auth, isolated_home / "auth.json")
        answer_name = "generator_answer.json" if output_schema else "generator_answer.tex"
        output = workdir / answer_name if blind else round_dir / answer_name
        command = [
            "codex", "exec", "--ephemeral", "--ignore-user-config", "--sandbox", "read-only",
        ]
        if blind:
            command.append("--skip-git-repo-check")
        command += ["--cd", str(workdir), "--json", "--output-last-message", str(output)]
        if output_schema:
            command += ["--output-schema", str(output_schema)]
        command += ["--model", model or "gpt-6-sol", "--config",
                    f'model_reasoning_effort="{reasoning_effort}"']
        command.append("-")
        if blind:
            # The original repository is absent from this process's filesystem view.
            wrapper = ["bwrap", "--die-with-parent", "--unshare-pid",
                       "--ro-bind", "/", "/", "--dev-bind", "/dev", "/dev",
                       "--proc", "/proc", "--tmpfs", str(ROOT),
                       "--tmpfs", str(Path.home() / ".codex"),
                       "--bind", str(workdir),
                       str(workdir), "--setenv", "HOME", str(workdir),
                       "--unsetenv", "CODEX_HOME"]
            if not source.is_relative_to(ROOT):
                wrapper += ["--ro-bind", "/dev/null", str(source)]
            command = wrapper + ["--", *command]
        result = subprocess.run(command, input=prompt, text=True, capture_output=True,
                                cwd=workdir)
        generated = output.read_text(encoding="utf-8") if output.is_file() else None
    (round_dir / "generator_events.jsonl").write_text(result.stdout, encoding="utf-8")
    (round_dir / "generator_stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode or generated is None:
        raise RuntimeError(f"generator failed with exit code {result.returncode}; see {round_dir}")
    if blind:
        events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        if (not any(event.get("type") == "turn.completed" for event in events)
                or any(event.get("type") in ("turn.failed", "error") for event in events)
                or any(event.get("item", {}).get("type") not in ("agent_message", "reasoning")
                       for event in events if event.get("type", "").startswith("item."))):
            raise RuntimeError(f"blind generator used tools or did not finish cleanly; see {round_dir}")
    (round_dir / answer_name).write_text(generated, encoding="utf-8")
    return generated


def review_sketch(sketch_path: Path, round_dir: Path, numbers: list[int],
                  goal_file: Path | None = None, facts_file: Path | None = None,
                  audit_facts_file: Path | None = None) -> dict:
    command = ["bash", str(REVIEWER), "--structured"]
    if goal_file:
        command += ["--goal-file", str(goal_file)]
    if facts_file:
        command += ["--proved-facts", str(facts_file)]
    if audit_facts_file:
        command += ["--audit-facts", str(audit_facts_file)]
    command.append(str(sketch_path))
    result = subprocess.run(
        command,
        text=True, capture_output=True, cwd=ROOT,
    )
    (round_dir / "review_runner_stdout.txt").write_text(result.stdout, encoding="utf-8")
    (round_dir / "review_runner_stderr.txt").write_text(result.stderr, encoding="utf-8")
    match = re.search(r"^Results: (.+)$", result.stdout, re.MULTILINE)
    if result.returncode or match is None:
        raise RuntimeError(f"review failed with exit code {result.returncode}; see {round_dir}")
    review_dir = Path(match.group(1))
    answer = json.loads((review_dir / "answer.json").read_text(encoding="utf-8"))
    audit = json.loads((review_dir / "audit.json").read_text(encoding="utf-8"))
    if audit.get("review_mode") != "source_assisted" or audit.get("clean") is not True:
        raise RuntimeError(f"review completion audit failed; see {review_dir}")
    lookups = answer.get("source_lookups")
    fields = ("declaration", "source", "purpose", "step", "finding")
    if (not isinstance(lookups, list) or
            any(not isinstance(item, dict) or
                any(not isinstance(item.get(field), str) or not item[field].strip()
                    for field in fields) for item in lookups)):
        raise ValueError(f"review omitted source lookup evidence; see {review_dir}")
    if bool(lookups) != bool(audit.get("tool_event_count", 0)):
        raise ValueError(f"review source lookups do not match tool activity; see {review_dir}")
    if answer.get("target_proof_used") is not False:
        raise ValueError(f"review relied on the target proof; see {review_dir}")
    if audit_facts_file:
        supplied = json.loads(audit_facts_file.read_text(encoding="utf-8"))
        fact_verdicts = answer.get("fact_verdicts")
        if (not isinstance(fact_verdicts, list)
                or any(not isinstance(item, dict) for item in fact_verdicts)
                or [item.get("lean_name") for item in fact_verdicts] !=
                [item.get("lean_name") or "background:basic" for item in supplied]):
            raise ValueError(f"review omitted ordered fact verdicts; see {review_dir}")
    gaps = answer.get("gap_reviews", [])
    if [item.get("number") for item in gaps] != numbers:
        raise ValueError(f"review did not assess each gap in order; see {review_dir}")
    if not all(item.get("proof", "").strip() for item in gaps):
        raise ValueError(f"review omitted a gap proof or failed attempt; see {review_dir}")
    if (not isinstance(answer.get("conditional_argument_closes"), bool)
            or not answer.get("conditional_argument", "").strip()
            or not isinstance(answer.get("full_argument_closes"), bool)
            or not answer.get("full_argument", "").strip()):
        raise ValueError(f"review omitted the conditional or final argument; see {review_dir}")
    if (not isinstance(answer.get("issues"), list)
            or not isinstance(answer.get("repair_suggestions"), list)
            or len(answer["issues"]) != len(answer["repair_suggestions"])
            or any(not isinstance(issue, str) or not issue.strip()
                   for issue in answer["issues"])
            or any(not isinstance(suggestion, str) or not suggestion.strip()
                   for suggestion in answer["repair_suggestions"])
            or ((not answer["full_argument_closes"] or
                 any(item.get("status") != "proved informally" for item in gaps))
                and not answer["issues"])):
        raise ValueError(f"review must pair each issue with a repair suggestion; see {review_dir}")
    if answer["full_argument_closes"] and not answer["conditional_argument_closes"]:
        answer["full_argument_closes"] = False
        answer.setdefault("issues", []).append(
            "Reviewer supplied a reconstruction after finding that the frozen proof does not "
            "conditionally close; the reconstruction is not part of the submitted proof.")
        answer["repair_suggestions"].append(
            "Add the missing connection to the frozen proof and submit it for a new review.")
    answer["review_dir"] = str(review_dir.relative_to(ROOT))
    answer["review_mode"] = audit["review_mode"]
    answer["review_audit"] = str((review_dir / "audit.json").relative_to(ROOT))
    answer["tool_events"] = str((review_dir / "tool_events.jsonl").relative_to(ROOT))
    return answer


def overall_decide(prompt: str, decision_dir: Path, failed: list[int],
                   expandable: list[int], model: str | None) -> dict:
    decision_dir.mkdir()
    (decision_dir / "input.txt").write_text(prompt, encoding="utf-8")
    answer_path = decision_dir / "answer.json"
    command = [
        "codex", "exec", "--ephemeral", "--ignore-user-config", "--sandbox", "read-only",
        "--cd", str(ROOT), "--json", "--output-schema", str(OVERALL_SCHEMA),
        "--output-last-message", str(answer_path),
    ]
    command += ["--model", model or "gpt-6-luna"]
    command.append("-")
    result = subprocess.run(command, input=prompt, text=True, capture_output=True, cwd=ROOT)
    (decision_dir / "events.jsonl").write_text(result.stdout, encoding="utf-8")
    (decision_dir / "stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode or not answer_path.is_file():
        raise RuntimeError(f"overall agent failed with exit code {result.returncode}; see {decision_dir}")
    try:
        event_types = [json.loads(line).get("type") for line in result.stdout.splitlines() if line.strip()]
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"overall agent produced invalid event log; see {decision_dir}") from exc
    if "turn.completed" not in event_types or any(
        kind in ("turn.failed", "error") for kind in event_types
    ):
        raise RuntimeError(f"overall agent did not finish cleanly; see {decision_dir}")
    answer = json.loads(answer_path.read_text(encoding="utf-8"))
    action = answer.get("action")
    gap = answer.get("gap_number")
    reason = answer.get("reason")
    guidance = answer.get("revision_guidance")
    if (not isinstance(gap, int) or isinstance(gap, bool)
            or not isinstance(reason, str) or not reason.strip()
            or not isinstance(guidance, str)):
        raise ValueError(f"overall agent gave an incomplete decision; see {decision_dir}")
    if action == "expand_gap":
        if gap not in expandable or guidance:
            raise ValueError(f"overall agent selected an ineligible gap {gap}; see {decision_dir}")
    elif action == "revise_sketch":
        if gap not in [0, *failed] or not guidance.strip():
            raise ValueError(f"overall agent gave invalid revision guidance; see {decision_dir}")
    else:
        raise ValueError(f"overall agent gave unknown action {action}; see {decision_dir}")
    return answer


def main() -> None:
    # With no explicit theorem selection, trace the RH theorem tree. Explicit
    # --source/--target calls retain the original single-theorem workflow.
    if not any(arg in ("--source", "--target", "--resume-run") or
               arg.startswith(("--source=", "--target=", "--resume-run="))
               for arg in sys.argv[1:]):
        if __package__:
            from .run_rh_sketch_tree import main as tree_main
        else:
            from run_rh_sketch_tree import main as tree_main
        tree_main(sys.argv[1:])
        return
    legacy_mode = "--legacy-sketch-loop" in sys.argv[1:]
    prior = None
    if not legacy_mode:
        resume = next((sys.argv[i + 1] for i, value in enumerate(sys.argv[:-1])
                       if value == "--resume-run"), None)
        resume = resume or next((value.split("=", 1)[1] for value in sys.argv[1:]
                                 if value.startswith("--resume-run=")), None)
        if resume:
            prior = json.loads(Path(resume).read_text(encoding="utf-8"))
            legacy_mode = prior.get("schema") == "informal-sketch-loop/v6"
    if not legacy_mode:
        if __package__:
            from .full_proof_first import main as full_main
        else:
            from full_proof_first import main as full_main
        arguments = sys.argv[1:]
        if prior:
            if not any(arg == "--source" or arg.startswith("--source=") for arg in arguments):
                arguments += ["--source", str(ROOT / prior["source"])]
            if not any(arg == "--target" or arg.startswith("--target=") for arg in arguments):
                arguments += ["--target", prior["target"]]
        full_main(arguments)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-sketch-loop", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--target")
    parser.add_argument("--max-rounds", type=int, default=3,
                        help="maximum total sketch generations, including child gaps")
    parser.add_argument("--max-depth", type=int, default=4)
    parser.add_argument("--model", help="Model override for sketch generation")
    parser.add_argument("--reasoning-effort", choices=("low", "medium", "high", "xhigh", "max", "ultra"),
                        default="medium")
    parser.add_argument("--overall-model", help="Model override for overall decisions")
    parser.add_argument("--force", action="store_true", help="repeat a target already passed")
    parser.add_argument("--resume-run", type=Path,
                        help="continue an existing run.json from its last reviewed sketch")
    parser.add_argument("--dry-run", action="store_true", help="show inputs without starting agents")
    args = parser.parse_args()
    if args.resume_run:
        saved_path = args.resume_run.resolve()
        if saved_path.name != "run.json" or not saved_path.is_file():
            parser.error("--resume-run must point to an existing run.json")
        saved = json.loads(saved_path.read_text(encoding="utf-8"))
        args.target = args.target or saved.get("target")
        if args.source is None and saved.get("source"):
            saved_source = Path(saved["source"])
            args.source = saved_source if saved_source.is_absolute() else ROOT / saved_source
    args.source = args.source or DEFAULT_SOURCE
    args.target = args.target or DEFAULT_TARGET
    if args.max_rounds < 1:
        parser.error("--max-rounds must be positive")
    if args.max_depth < 0:
        parser.error("--max-depth must be nonnegative")
    source = args.source.resolve()
    if not source.is_file():
        parser.error(f"source does not exist: {source}")
    source_bytes = source.read_bytes()
    source_hash = digest(source_bytes)
    prompt_bytes = SUMMARIZER.read_bytes()
    overall_prompt_bytes = OVERALL_PROMPT.read_bytes()
    if args.dry_run:
        print(f"Target: {args.target}\nSource: {source}\nSHA-256: {source_hash}")
        print(f"Maximum sketch generations: {args.max_rounds}\nMaximum gap depth: {args.max_depth}")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    slug = re.sub(r"[^A-Za-z0-9]+", "_", args.target).strip("_")
    if args.force and args.resume_run:
        parser.error("--force cannot be combined with --resume-run")
    if not args.force and not args.resume_run:
        for prior in sorted((ROOT / "harness/runs").glob(f"{slug}_*/run.json"), reverse=True):
            record = json.loads(prior.read_text(encoding="utf-8"))
            if (record.get("target") == args.target
                    and record.get("source_sha256") == source_hash
                    and record.get("summarizer_prompt_sha256") == digest(prompt_bytes)
                    and record.get("schema") == "informal-sketch-loop/v6"
                    and record.get("status") == "local_informal_passed"):
                print(f"Already passed: {prior}\nUse --force to repeat, or select another target.")
                return
    if args.resume_run:
        run_path = args.resume_run.resolve()
        run_dir = run_path.parent
        if run_path.name != "run.json" or not run_path.is_file():
            parser.error("--resume-run must point to an existing run.json")
        run = json.loads(run_path.read_text(encoding="utf-8"))
        if (run.get("schema") != "informal-sketch-loop/v6" or
                run.get("target") != args.target or
                run.get("source_sha256") != source_hash or
                run.get("summarizer_prompt_sha256") != digest(prompt_bytes) or
                run.get("overall_prompt_sha256") != digest(overall_prompt_bytes)):
            parser.error("saved run does not match the target, source, or prompts")
        if run.get("status") == "local_informal_passed":
            print(f"Already passed: {run_path}")
            return
        if args.max_rounds <= len(run["rounds"]):
            parser.error("--max-rounds must exceed the number of saved generations")
        run.update(max_rounds=args.max_rounds, max_depth=args.max_depth, status="running")
        run.pop("error", None)
    else:
        run_dir = ROOT / "harness/runs" / f"{slug}_{stamp}"
        run_dir.mkdir(parents=True, exist_ok=False)
        run = {
            "schema": "informal-sketch-loop/v6", "target": args.target,
            "source": str(source.relative_to(ROOT)) if source.is_relative_to(ROOT) else str(source),
            "source_sha256": source_hash, "summarizer_prompt_sha256": digest(prompt_bytes),
            "overall_prompt_sha256": digest(overall_prompt_bytes),
            "max_rounds": args.max_rounds, "max_depth": args.max_depth,
            "rounds": [], "status": "running",
        }
    write_json(run_dir / "run.json", run)
    next_gap = 1 + max((n for item in run["rounds"] for n in item.get("gap_numbers", [])),
                       default=0)
    resume_record = next((item for item in reversed(run["rounds"])
                          if item.get("parent_gap") is None and item.get("sketch")
                          and item.get("review") and item.get("status") != "local_informal_passed"), None)
    reported_rounds: set[int] = set()

    def progress(number: int, message: str) -> None:
        print(f"[{args.target} 第 {number}/{args.max_rounds} 轮] {message}", flush=True)

    def finish_round(record: dict) -> None:
        number = record["number"]
        if number not in reported_rounds:
            progress(number, f"结束：{record['status']}")
            reported_rounds.add(number)

    def save() -> None:
        write_json(run_dir / "run.json", run)

    def solve(goal: str, depth: int, parent_gap: int | None = None,
              parent_sketch: str | None = None,
              initial_feedback: str = "") -> tuple[bool, str]:
        nonlocal next_gap
        feedback = initial_feedback
        local_rounds = 0
        while (len(run["rounds"]) < args.max_rounds
               and (parent_gap is None or local_rounds < 2)):
            local_rounds += 1
            blind = parent_gap is not None and local_rounds == 1
            number = len(run["rounds"]) + 1
            round_dir = run_dir / f"round_{number:02d}"
            round_dir.mkdir()
            first_gap = next_gap
            prompt = prompt_bytes.decode("utf-8") + (
                f"\n\nTarget declaration: {args.target}\n"
                f"Source file: {source}\nSource SHA-256: {source_hash}\n"
                "The complete target source follows. Read relevant imported prerequisites if needed.\n"
                "```lean\n" + source_bytes.decode("utf-8") + "\n```\n"
                f"\nYour exact current goal is: {goal}\n"
                f"Number this sketch's gaps consecutively starting with Gap {first_gap}. "
                "Do not use another gap as an allowed fact.\n"
            )
            if parent_gap is not None:
                prompt += (
                    f"\nThis is a child sketch for Gap {parent_gap} of the frozen parent sketch. "
                    "Prove that exact gap, including its hypotheses and conclusion. "
                    "Use the parent sketch for notation and genuinely allowed facts only; "
                    "do not assume any other parent gap.\n"
                    f"Parent sketch:\n```tex\n{parent_sketch}\n```\n"
                )
            if blind:
                prompt = (
                    "You are proving a mathematical gap independently. Do not call tools or read files. "
                    "Use only the exact gap statement and the parent sketch's genuinely allowed facts. "
                    "Other parent gaps are not established facts. Write a complete, compilable LaTeX document "
                    "of at most 500 English words with sections Main line and Allowed facts. "
                    "Give a complete informal proof of the exact goal, with no new gaps, sorry, or assumed "
                    "intermediate claims. Do not include a Gaps to prove independently section. "
                    "If there are no Allowed facts, leave that section empty without a list or macros. "
                    "Output only LaTeX source.\n\n"
                    f"Exact goal: {goal}\n\nParent sketch for notation and allowed facts:\n"
                    f"```tex\n{parent_sketch}\n```\n"
                )
            if feedback and not blind:
                prompt += "\nRevise this goal's prior sketch using these concrete failures:\n" + feedback
            (round_dir / "generator_input.txt").write_text(prompt, encoding="utf-8")
            record: dict = {"number": number, "depth": depth, "parent_gap": parent_gap,
                            "mode": "blind_no_gap_proof" if blind else "source_aware_sketch",
                            "goal": goal, "status": "generating"}
            run["rounds"].append(record)
            save()
            task = (f"盲证 Gap {parent_gap}" if blind else
                    f"生成 Gap {parent_gap} 的子草图" if parent_gap is not None else
                    "生成定理草图")
            progress(number, f"开始：{task}；深度 {depth}")
            sketch = codex_generate(prompt, round_dir, args.model, blind=blind,
                                    **({} if args.reasoning_effort == "medium" else
                                       {"reasoning_effort": args.reasoning_effort}),
                                    source=source if blind else None)
            if digest(source.read_bytes()) != source_hash:
                raise RuntimeError("source changed during generation")
            sketch_path = round_dir / f"{slug}_{stamp}_round_{number:02d}.tex"
            sketch_path.write_text(sketch.rstrip() + "\n", encoding="utf-8")
            try:
                numbers, words = validate_sketch(sketch, sketch_path, first_gap,
                                                 allow_no_gaps=blind)
                allowed_facts = inventory(sketch, args.target)
                compile_sketch(sketch_path)
            except ValueError as exc:
                record.update(status="invalid_sketch", issue=str(exc))
                feedback = f"Previous draft:\n{sketch}\nValidation failure: {exc}\n"
                save()
                finish_round(record)
                continue
            progress(number, "核验 Allowed facts 的描述与 Lean 声明")
            fact_audit_dir = round_dir / "fact_audit"
            facts_ok, allowed_facts, fact_issue = audit_allowed_facts(
                allowed_facts, args.target, fact_audit_dir, args.overall_model)
            record.update(allowed_facts=allowed_facts,
                          fact_audit=str(fact_audit_dir.relative_to(ROOT)))
            if not facts_ok:
                record.update(status="invalid_allowed_facts", issue=fact_issue)
                feedback = (f"Previous draft:\n{sketch}\nAllowed facts audit failure: "
                            f"{fact_issue}\nRevise the claims or the main route; do not assume "
                            "the missing stronger result.\n")
                save()
                finish_round(record)
                continue
            next_gap += len(numbers)
            metadata = {
                "schema": "informal-proof-sketch/v6", "target": goal,
                "source_file": run["source"], "source_sha256": source_hash,
                "format": "latex", "sketch_sha256": digest(sketch_path.read_bytes()),
                "gap_count": len(numbers), "gap_numbers": numbers,
                "allowed_facts": allowed_facts,
                "fact_audit_status": "passed", "fact_audit": record["fact_audit"],
                "word_count": words, "pdf_compiled": True,
                "review_status": "draft_not_reviewed",
            }
            metadata_path = sketch_path.with_suffix(".json")
            write_json(metadata_path, metadata)
            record.update(status="reviewing", sketch=str(sketch_path.relative_to(ROOT)),
                          gap_numbers=numbers, allowed_facts=allowed_facts,
                          word_count=words, pdf_compiled=True)
            save()
            progress(number, f"草图已生成；复核 {len(numbers)} 个 Gap")
            goal_file = None
            if parent_gap is not None:
                goal_file = round_dir / "parent_goal.txt"
                goal_file.write_text(
                    f"Prove exactly Gap {parent_gap} from this parent sketch. "
                    "The other gaps in it are not established facts.\n"
                    f"```tex\n{parent_sketch}\n```\n", encoding="utf-8",
                )
            proved_facts: dict[int, str] = {}
            review_number = 0
            while True:
                review_number += 1
                review_dir = round_dir / f"review_{review_number:02d}"
                review_dir.mkdir()
                facts_file = None
                if proved_facts:
                    facts_file = review_dir / "proved_facts.txt"
                    facts_file.write_text("\n\n".join(
                        f"Gap {n} has been independently proved as follows:\n{proof}"
                        for n, proof in sorted(proved_facts.items())
                    ) + "\n", encoding="utf-8")
                progress(number, f"开始第 {review_number} 次独立复核")
                verdict = review_sketch(sketch_path, review_dir, numbers, goal_file, facts_file)
                write_json(review_dir / "verdict.json", verdict)
                record["review"] = verdict["review_dir"]
                record["review_mode"] = verdict.get("review_mode", "source_assisted")
                record["source_lookups"] = verdict.get("source_lookups", [])
                record["review_audit"] = verdict.get("review_audit")
                record["review_tool_events"] = verdict.get("tool_events")
                passed = verdict["conditional_argument_closes"] and verdict["full_argument_closes"] and all(
                    item["status"] == "proved informally" for item in verdict["gap_reviews"]
                )
                if passed:
                    if digest(source.read_bytes()) != source_hash:
                        raise RuntimeError("source changed during review")
                    record["status"] = "local_informal_passed"
                    metadata["review_status"] = "local_informal_passed"
                    metadata["review_record"] = verdict["review_dir"]
                    metadata["review_mode"] = record["review_mode"]
                    write_json(metadata_path, metadata)
                    save()
                    finish_round(record)
                    proof = "\n\n".join(
                        [f"Gap {item['number']} proof:\n{item['proof']}"
                         for item in verdict["gap_reviews"]]
                        + [f"Full argument for the current goal:\n{verdict['full_argument']}"]
                    )
                    return True, proof
                if blind:
                    feedback = ("Blind no-gap proof did not pass independent review. "
                                "Now use the Lean source to write a child sketch with explicit gaps.\n"
                                + json.dumps(verdict, indent=2, ensure_ascii=False))
                    break
                failed = [item["number"] for item in verdict["gap_reviews"]
                          if item["status"] != "proved informally" and item["number"] not in proved_facts]
                if len(run["rounds"]) >= args.max_rounds:
                    feedback = (f"Previous sketch:\n{sketch}\n\nIndependent review verdict:\n"
                                + json.dumps(verdict, indent=2, ensure_ascii=False))
                    break
                child_succeeded = False
                child_failure = ""
                decision_number = 0
                while True:
                    decision_number += 1
                    expandable = (failed if verdict["conditional_argument_closes"]
                                  and depth < args.max_depth else [])
                    decision_dir = review_dir / f"overall_{decision_number:02d}"
                    decision_prompt = overall_prompt_bytes.decode("utf-8") + (
                        f"\n\nRoot target: {args.target}\nCurrent goal: {goal}\n"
                        f"Current depth: {depth}; maximum depth: {args.max_depth}\n"
                        f"Source file: {source}\nSource SHA-256: {source_hash}\n"
                        f"Failed gap numbers: {failed}\nEligible gaps to expand: {expandable}\n"
                        "If the eligible list is empty, choose revise_sketch.\n"
                        f"\nFrozen current sketch:\n```tex\n{sketch}\n```\n"
                        "\nIndependent review verdict:\n"
                        + json.dumps(verdict, indent=2, ensure_ascii=False)
                        + "\n\nAlready proved child goals:\n"
                        + json.dumps(proved_facts, indent=2, ensure_ascii=False)
                        + f"\n\nMost recent failed child attempt:\n{child_failure or 'None'}\n"
                    )
                    progress(number, "复核未通过；请求整体决策")
                    decision = overall_decide(decision_prompt, decision_dir, failed,
                                              expandable, args.overall_model)
                    record.setdefault("overall_decisions", []).append({
                        **decision, "record": str((decision_dir / "answer.json").relative_to(ROOT)),
                    })
                    save()
                    if decision["action"] == "revise_sketch":
                        progress(number, "整体决策：修订草图")
                        feedback = (
                            f"Previous sketch:\n{sketch}\n\nIndependent review verdict:\n"
                            + json.dumps(verdict, indent=2, ensure_ascii=False)
                            + f"\nOverall agent's revision target: {decision['gap_number']}\n"
                            + f"Reason: {decision['reason']}\n"
                            + f"Revision guidance: {decision['revision_guidance']}\n"
                            + f"Failed child attempt: {child_failure or 'None'}\n"
                        )
                        break
                    selected = decision["gap_number"]
                    progress(number, f"整体决策：展开 Gap {selected}")
                    record.update(status="expanding_gap", selected_gap=selected)
                    save()
                    child_goal = f"Gap {selected}: {gap_text(sketch, selected)}"
                    child_ok, child_proof = solve(child_goal, depth + 1, selected,
                                                  sketch, child_failure)
                    if child_ok:
                        proved_facts[selected] = child_proof
                        record["proved_child_goals"] = proved_facts
                        record["status"] = "reviewing_with_child_proof"
                        save()
                        child_succeeded = True
                        break
                    child_failure = f"Gap {selected}: {child_proof}"
                    record["last_child_failure"] = child_failure
                    save()
                    if len(run["rounds"]) >= args.max_rounds:
                        feedback = f"Child attempt failed; sketch budget exhausted.\n{child_failure}\n"
                        break
                if child_succeeded:
                    continue
                if feedback:
                    break
            record["status"] = "needs_revision"
            metadata["review_status"] = "review_failed"
            metadata["review_record"] = record["review"]
            write_json(metadata_path, metadata)
            save()
            finish_round(record)
        return False, feedback

    def resume_root(record: dict) -> bool:
        """Continue from the frozen root sketch and its latest independent verdict."""
        sketch_path = ROOT / record["sketch"]
        if not sketch_path.is_file():
            raise RuntimeError(f"saved sketch is missing: {sketch_path}")
        sketch = sketch_path.read_text(encoding="utf-8")
        metadata_path = sketch_path.with_suffix(".json")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("sketch_sha256") != digest(sketch_path.read_bytes()):
            raise RuntimeError("saved sketch differs from its frozen metadata")
        round_dir = run_dir / f"round_{record['number']:02d}"
        reviews = sorted(round_dir.glob("review_*/verdict.json"))
        if not reviews:
            raise RuntimeError("saved root sketch has no independent verdict")
        verdict = json.loads(reviews[-1].read_text(encoding="utf-8"))
        proved_facts = {int(n): proof for n, proof in
                        record.get("proved_child_goals", {}).items()}
        # Older runs did not copy successful child proofs into the parent record.
        for child in run["rounds"]:
            parent_number = child.get("parent_gap")
            if (parent_number not in record["gap_numbers"] or
                    child.get("status") != "local_informal_passed" or
                    parent_number in proved_facts):
                continue
            child_reviews = sorted((run_dir / f"round_{child['number']:02d}").glob(
                "review_*/verdict.json"))
            if child_reviews:
                child_verdict = json.loads(child_reviews[-1].read_text(encoding="utf-8"))
                proved_facts[parent_number] = "\n\n".join(
                    [f"Gap {item['number']} proof:\n{item['proof']}"
                     for item in child_verdict["gap_reviews"]]
                    + [f"Full argument for the current goal:\n"
                       f"{child_verdict['full_argument']}"])
        if proved_facts:
            record["proved_child_goals"] = proved_facts
            save()
        child_failure = record.get("last_child_failure", "")
        while len(run["rounds"]) < args.max_rounds:
            failed = [item["number"] for item in verdict["gap_reviews"]
                      if item["status"] != "proved informally"
                      and item["number"] not in proved_facts]
            expandable = failed if verdict["conditional_argument_closes"] and args.max_depth > 0 else []
            review_dir = reviews[-1].parent
            decision_number = 1 + max(
                (int(p.name.removeprefix("overall_"))
                 for p in review_dir.glob("overall_*")), default=0)
            decision_dir = review_dir / f"overall_{decision_number:02d}"
            decision_prompt = overall_prompt_bytes.decode("utf-8") + (
                f"\n\nRoot target: {args.target}\nCurrent goal: {args.target}\n"
                f"Current depth: 0; maximum depth: {args.max_depth}\n"
                f"Source file: {source}\nSource SHA-256: {source_hash}\n"
                f"Failed gap numbers: {failed}\nEligible gaps to expand: {expandable}\n"
                "If the eligible list is empty, choose revise_sketch.\n"
                f"\nFrozen current sketch:\n```tex\n{sketch}\n```\n"
                "\nIndependent review verdict:\n"
                + json.dumps(verdict, indent=2, ensure_ascii=False)
                + "\n\nAlready proved child goals:\n"
                + json.dumps(proved_facts, indent=2, ensure_ascii=False)
                + f"\n\nMost recent failed child attempt:\n{child_failure or 'None'}\n"
            )
            progress(record["number"], "从已保存复核结论请求整体决策")
            decision = overall_decide(decision_prompt, decision_dir, failed,
                                      expandable, args.overall_model)
            record.setdefault("overall_decisions", []).append({
                **decision, "record": str((decision_dir / "answer.json").relative_to(ROOT))})
            save()
            if decision["action"] == "revise_sketch":
                feedback = (f"Previous sketch:\n{sketch}\n\nIndependent review verdict:\n"
                            + json.dumps(verdict, indent=2, ensure_ascii=False)
                            + f"\nOverall agent's revision target: {decision['gap_number']}\n"
                            + f"Reason: {decision['reason']}\n"
                            + f"Revision guidance: {decision['revision_guidance']}\n"
                            + f"Failed child attempt: {child_failure or 'None'}\n")
                return solve(args.target, 0, initial_feedback=feedback)[0]
            selected = decision["gap_number"]
            record.update(status="expanding_gap", selected_gap=selected)
            save()
            child_goal = f"Gap {selected}: {gap_text(sketch, selected)}"
            child_ok, child_proof = solve(child_goal, 1, selected, sketch, child_failure)
            if not child_ok:
                child_failure = f"Gap {selected}: {child_proof}"
                record["last_child_failure"] = child_failure
                record["status"] = "needs_revision"
                save()
                continue
            proved_facts[selected] = child_proof
            record["proved_child_goals"] = proved_facts
            record["status"] = "reviewing_with_child_proof"
            save()
            review_number = max(int(p.parent.name.removeprefix("review_")) for p in reviews) + 1
            next_review = round_dir / f"review_{review_number:02d}"
            next_review.mkdir()
            facts_file = next_review / "proved_facts.txt"
            facts_file.write_text("\n\n".join(
                f"Gap {n} has been independently proved as follows:\n{proof}"
                for n, proof in sorted(proved_facts.items())) + "\n", encoding="utf-8")
            verdict = review_sketch(sketch_path, next_review, record["gap_numbers"],
                                    None, facts_file)
            write_json(next_review / "verdict.json", verdict)
            reviews.append(next_review / "verdict.json")
            record["review"] = verdict["review_dir"]
            if (verdict["conditional_argument_closes"] and verdict["full_argument_closes"]
                    and all(item["status"] == "proved informally"
                            for item in verdict["gap_reviews"])):
                if digest(source.read_bytes()) != source_hash:
                    raise RuntimeError("source changed during review")
                record["status"] = "local_informal_passed"
                metadata["review_status"] = "local_informal_passed"
                metadata["review_record"] = verdict["review_dir"]
                write_json(metadata_path, metadata)
                save()
                return True
            record["status"] = "needs_revision"
            save()
        return False

    try:
        passed = resume_root(resume_record) if args.resume_run and resume_record else \
            solve(args.target, 0)[0]
        run["status"] = "local_informal_passed" if passed else "round_limit_reached"
    except Exception as exc:
        run["status"] = "error"
        run["error"] = str(exc)
        if run["rounds"]:
            record = run["rounds"][-1]
            if record["number"] not in reported_rounds:
                progress(record["number"], f"结束：出错（{exc}）")
        raise
    finally:
        write_json(run_dir / "run.json", run)
        print(f"Run: {run_dir}\nStatus: {run['status']}")


if __name__ == "__main__":
    main()
