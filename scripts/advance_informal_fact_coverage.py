#!/usr/bin/env python3
"""Generate missing reviewed proofs in the Allowed facts closure.

Failed proof runs remain in harness/runs and are skipped until explicitly retried.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

try:
    from .check_informal_fact_coverage import DEFAULT_AUDIT, ROOT, check, sha256
except ImportError:
    from check_informal_fact_coverage import DEFAULT_AUDIT, ROOT, check, sha256


BASE_AUDIT = ROOT / DEFAULT_AUDIT
AUTO_AUDIT = ROOT / "harness/audits/informal_auto_inventory.audit"
COVERAGE = ROOT / "harness/audits/informal_auto_coverage.audit"


def passing_runs(names: set[str]) -> dict[str, Path]:
    """Find saved passing runs so an interrupted invocation does not regenerate them."""
    found = {}
    for path in sorted((ROOT / "harness/runs").glob("*/run.json")):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
            source = ROOT / run["source"]
            if (run.get("target") in names and run.get("full_proof_status") == "review_passed"
                    and source.is_file() and sha256(source) == run.get("source_sha256")):
                found[run["target"]] = path
        except (KeyError, ValueError, OSError):
            continue
    return found


def failed_runs(names: set[str]) -> dict[str, Path]:
    """Find exhausted proof runs whose source still matches the current file."""
    found = {}
    for path in sorted((ROOT / "harness/runs").glob("*/run.json")):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
            source = ROOT / run["source"]
            if (run.get("target") in names and run.get("status") == "proof_budget_exhausted"
                    and source.is_file() and sha256(source) == run.get("source_sha256")):
                found[run["target"]] = path
        except (KeyError, ValueError, OSError):
            continue
    return found


def select_next(coverage: dict, audit: dict,
                excluded: set[str] | None = None) -> tuple[str, str, int | None] | None:
    missing = set(coverage["missing_proofs"]) - (excluded or set())
    locations = defaultdict(set)
    for record in audit["reviewed_targets"].values():
        run = json.loads((ROOT / record["run"]).read_text(encoding="utf-8"))
        attempts = [attempt for attempt in run.get("proof_attempts", [])
                    if attempt.get("status") == "full_proof_review_passed"
                    and attempt.get("full_proof") == record["proof"]]
        if len(attempts) != 1:
            continue
        for fact in attempts[0].get("allowed_facts", []):
            if fact.get("audit_status") == "pending_dependency" and fact.get("lean_name") in missing:
                locations[fact["lean_name"]].add((fact.get("source"), fact.get("line")))
    paths = defaultdict(list)
    for issue in coverage["issues"]:
        if issue["kind"] == "missing_reviewed_proof":
            paths[issue["path"][-1]].append(issue["path"])
    ranking = sorted(missing, key=lambda name: (
        -len({path[-2] for path in paths[name] if len(path) > 1}),
        -len(paths[name]), min(map(len, paths[name])), name))
    for name in ranking:
        candidates = locations[name]
        if len(candidates) != 1:
            raise ValueError(f"{name}: expected one source location, found {sorted(candidates, key=str)}")
        source, line = next(iter(candidates))
        if not source or not (ROOT / source).is_file():
            raise ValueError(f"{name}: source file is missing: {source}")
        return name, source, line
    return None


def refresh(base: dict, extra_runs: dict[str, Path]) -> dict:
    command = [sys.executable, "-m", "scripts.audit_grh_frontier", "--max-depth", "10",
               "--output", str(AUTO_AUDIT.relative_to(ROOT))]
    paths = {*(ROOT / path for path in base["additional_runs"]), *extra_runs.values()}
    for path in sorted(paths):
        command += ["--additional-run", str(path.relative_to(ROOT))]
    subprocess.run(command, cwd=ROOT, check=True)
    return json.loads(AUTO_AUDIT.read_text(encoding="utf-8"))


def save_coverage(audit_path: Path, roots: list[str]) -> dict:
    result = check(ROOT, audit_path, roots)
    COVERAGE.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    return result


def reconcile(base: dict, extra: dict[str, Path]) -> tuple[dict, dict, dict[str, Path]]:
    """Reuse passing runs, including runs discovered through newly exposed facts."""
    while True:
        audit = refresh(base, extra)
        coverage = save_coverage(AUTO_AUDIT, base["roots"])
        reusable = passing_runs(set(coverage["missing_proofs"]))
        new = {name: path for name, path in reusable.items() if name not in extra}
        if not new:
            return audit, coverage, extra
        extra.update(new)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-targets", type=int, default=1,
                        help="maximum new proof runs this invocation (default: 1)")
    parser.add_argument("--max-rounds", type=int, default=3)
    parser.add_argument("--model", default="gpt-6-sol")
    parser.add_argument("--reasoning-effort", choices=("low", "medium", "high", "xhigh", "max", "ultra"),
                        default="medium")
    parser.add_argument("--retry-failed", action="store_true",
                        help="retry targets with a saved proof_budget_exhausted run")
    parser.add_argument("--dry-run", action="store_true", help="show the next target without writing")
    args = parser.parse_args()
    if args.max_targets < 1 or args.max_rounds < 1:
        parser.error("--max-targets and --max-rounds must be positive")
    base = json.loads(BASE_AUDIT.read_text(encoding="utf-8"))
    roots = base["roots"]
    coverage = check(ROOT, BASE_AUDIT, roots)
    if any(item["kind"] != "missing_reviewed_proof" for item in coverage["issues"]):
        parser.error("coverage has record errors; fix them before generating another proof")
    extra = passing_runs(set(coverage["missing_proofs"]))
    if args.dry_run:
        if extra:
            print(f"Saved passing runs awaiting inventory refresh: {', '.join(sorted(extra))}")
        else:
            failed = {} if args.retry_failed else failed_runs(set(coverage["missing_proofs"]))
            next_target = select_next(coverage, base, set(failed))
            print("Next: " + (f"{next_target[0]} ({next_target[1]}:{next_target[2]})"
                              if next_target else "no eligible targets"))
            if failed:
                print(f"Deferred failed targets: {', '.join(sorted(failed))}")
        return 0
    audit, coverage, extra = reconcile(base, extra)
    failed = {} if args.retry_failed else failed_runs(set(coverage["missing_proofs"]))
    failed_this_run = set()
    attempted = 0
    while coverage["status"] != "covered" and attempted < args.max_targets:
        if any(item["kind"] != "missing_reviewed_proof" for item in coverage["issues"]):
            print(f"Record error; inspect {COVERAGE}", file=sys.stderr)
            return 1
        selected = select_next(coverage, audit, set(failed) | failed_this_run)
        if selected is None:
            break
        name, source, line = selected
        print(f"Next: {name} ({source}:{line})", flush=True)
        command = [sys.executable, "harness/run_sketch_loop.py", "--source", source,
                   "--target", name, "--proof-only", "--max-rounds", str(args.max_rounds),
                   "--model", args.model, "--reasoning-effort", args.reasoning_effort]
        if line is not None:
            command += ["--declaration-line", str(line)]
        prior_failure = failed_runs({name}).get(name)
        result = subprocess.run(command, cwd=ROOT)
        attempted += 1
        saved = passing_runs({name}).get(name)
        if result.returncode or saved is None:
            exhausted = failed_runs({name}).get(name)
            if exhausted is None or exhausted == prior_failure:
                print(f"Generation failed without a saved exhausted run for {name}; "
                      "inspect harness/runs/", file=sys.stderr)
                return 1
            failed[name] = exhausted
            failed_this_run.add(name)
            print(f"Deferred {name}: {exhausted}", file=sys.stderr)
            continue
        extra[name] = saved
        audit, coverage, extra = reconcile(base, extra)
        print(f"Coverage: {coverage['status']}; {len(coverage['missing_proofs'])} distinct missing proofs",
              flush=True)
    if failed:
        print("Deferred failed targets: " + ", ".join(sorted(failed)))
    print(f"Result: {coverage['status']}; report: {COVERAGE}")
    return 0 if coverage["status"] == "covered" or (attempted == args.max_targets
                                                     and not failed_this_run) else 1


if __name__ == "__main__":
    raise SystemExit(main())
