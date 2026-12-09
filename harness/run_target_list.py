"""Run the informal-proof harness sequentially for an explicit JSON target list."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def relative(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def save(path: Path, record: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def load_targets(path: Path) -> tuple[list[dict], str]:
    data = path.read_bytes()
    manifest = json.loads(data)
    if not isinstance(manifest, dict) or set(manifest) != {"targets"}:
        raise ValueError("target list must be a JSON object with a targets array")
    supplied = manifest["targets"]
    if not isinstance(supplied, list) or not supplied:
        raise ValueError("targets must be a nonempty array")
    targets = []
    seen = set()
    for index, item in enumerate(supplied, 1):
        if not isinstance(item, dict) or not {"source", "target"} <= set(item) or any(
                key not in {"source", "target", "declaration_line"} for key in item):
            raise ValueError(f"target {index} needs source and target, with optional declaration_line")
        source, target = item["source"], item["target"]
        line = item.get("declaration_line")
        if (not isinstance(source, str) or not source or not isinstance(target, str)
                or not target or (line is not None and (type(line) is not int or line < 1))):
            raise ValueError(f"target {index} has invalid fields")
        source_path = (ROOT / source).resolve()
        if not source_path.is_file() or source_path.suffix != ".lean":
            raise ValueError(f"target {index} source is not a Lean file: {source}")
        key = (str(source_path), target)
        if key in seen:
            raise ValueError(f"duplicate target: {source} {target}")
        seen.add(key)
        targets.append({"source": relative(source_path), "target": target,
                        **({"declaration_line": line} if line is not None else {})})
    return targets, hashlib.sha256(data).hexdigest()


def run_one(item: dict, args: argparse.Namespace, log_path: Path) -> tuple[str, str | None]:
    prior = ROOT / item["run"] if item.get("run") else None
    prior_record = json.loads(prior.read_text(encoding="utf-8")) if prior and prior.is_file() else {}
    command = [sys.executable, str(ROOT / "harness/run_sketch_loop.py"),
               "--source", str(ROOT / item["source"]), "--target", item["target"],
               "--max-rounds", str(args.max_rounds),
               "--max-depth", str(args.max_depth),
               "--max-gap-expansions", str(args.max_gap_expansions +
                                           len(prior_record.get("gap_expansions", []))),
               "--max-compression-rounds", str(args.max_compression_rounds +
                                                len(prior_record.get("compression_attempts", [])))]
    if item.get("declaration_line"):
        command += ["--declaration-line", str(item["declaration_line"])]
    if prior_record:
        command += ["--resume-run", str(prior)]
    if args.proof_only:
        command.append("--proof-only")
    if args.model:
        command += ["--model", args.model]
    if getattr(args, "reasoning_effort", None):
        command += ["--reasoning-effort", args.reasoning_effort]
    if args.overall_model:
        command += ["--overall-model", args.overall_model]
    if getattr(args, "probe_extract", None):
        command += ["--probe-extract", str(args.probe_extract.resolve())]
    markers = []
    recent = []
    with log_path.open("w", encoding="utf-8") as log:
        with subprocess.Popen(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, bufsize=1) as process:
            assert process.stdout is not None
            for line in process.stdout:
                print(line, end="", flush=True)
                log.write(line)
                if line.startswith(("Run: ", "Already passed: ")):
                    markers.append(line.strip())
                recent.append(line.strip())
                recent = recent[-20:]
            code = process.wait()
    run_path = None
    if markers:
        directory = Path(markers[-1].split(": ", 1)[1])
        run_path = directory if directory.name == "run.json" else directory / "run.json"
    if run_path and run_path.is_file():
        result = json.loads(run_path.read_text(encoding="utf-8"))
        return result.get("status", "error"), relative(run_path)
    if code:
        raise RuntimeError(f"runner exited {code}: {'; '.join(recent[-5:])}")
    raise RuntimeError("runner did not report a run")


def main(argv: list[str] | None = None) -> Path:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets-file", type=Path, required=True)
    parser.add_argument("--resume-batch", type=Path)
    parser.add_argument("--max-rounds", type=int, default=3)
    parser.add_argument("--max-depth", type=int, default=4)
    parser.add_argument("--max-gap-expansions", type=int, default=4)
    parser.add_argument("--max-compression-rounds", type=int, default=2)
    parser.add_argument("--proof-only", action="store_true")
    parser.add_argument("--skip-target", action="append", default=[], metavar="NAME",
                        help="skip this target in this batch run; repeat for multiple targets")
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", choices=("low", "medium", "high", "xhigh", "max", "ultra"),
                        default="medium")
    parser.add_argument("--overall-model")
    parser.add_argument("--probe-extract", type=Path,
                        help="probe-lean extract to supply direct dependencies to proof generation")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if (args.max_rounds < 1 or args.max_depth < 0 or args.max_gap_expansions < 0
            or args.max_compression_rounds < 1):
        parser.error("invalid proof, gap, depth, or compression budget")
    targets, manifest_hash = load_targets(args.targets_file.resolve())
    unknown_skips = set(args.skip_target) - {item["target"] for item in targets}
    if unknown_skips:
        parser.error(f"unknown targets to skip: {', '.join(sorted(unknown_skips))}")
    if args.dry_run:
        for index, item in enumerate(targets, 1):
            marker = " [skip]" if item["target"] in args.skip_target else ""
            print(f"{index}. {item['target']} ({item['source']}){marker}")
        return args.targets_file
    if args.resume_batch:
        batch_path = args.resume_batch.resolve()
        record = json.loads(batch_path.read_text(encoding="utf-8"))
        if (record.get("schema") != "informal-target-list/v1"
                or record.get("targets_file_sha256") != manifest_hash
                or [({k: v for k, v in item.items() if k in
                      {"source", "target", "declaration_line"}}) for item in record["items"]]
                != targets):
            parser.error("batch record does not match the target list")
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        batch_dir = ROOT / "harness/batches" / stamp
        batch_dir.mkdir(parents=True, exist_ok=False)
        batch_path = batch_dir / "batch.json"
        record = {"schema": "informal-target-list/v1",
                  "targets_file": str(args.targets_file.resolve()),
                  "targets_file_sha256": manifest_hash,
                  "status": "running",
                  "items": [{**target, "status": "pending"} for target in targets]}
    save(batch_path, record)
    for index, item in enumerate(record["items"], 1):
        if item["target"] in args.skip_target:
            item["status"] = "skipped"
            item["skip_reason"] = "explicit --skip-target"
            save(batch_path, record)
            print(f"[{index}/{len(targets)}] skipped {item['target']}", flush=True)
            continue
        if item["status"] == "local_informal_passed" or (
                args.proof_only and item.get("full_proof_status") == "review_passed"):
            continue
        item.pop("skip_reason", None)
        print(f"[{index}/{len(targets)}] {item['target']}", flush=True)
        log_path = batch_path.parent / f"target_{index:04d}.log"
        item["log"] = relative(log_path)
        item["status"] = "running"
        save(batch_path, record)
        try:
            item["status"], item["run"] = run_one(item, args, log_path)
            if item["run"] and (ROOT / item["run"]).is_file():
                item["full_proof_status"] = json.loads(
                    (ROOT / item["run"]).read_text(encoding="utf-8")).get("full_proof_status")
            item.pop("error", None)
        except Exception as exc:
            item["status"] = "error"
            item["error"] = str(exc)
            print(f"[{index}/{len(targets)}] error: {exc}", flush=True)
        save(batch_path, record)
    if args.proof_only and all(item.get("full_proof_status") == "review_passed"
                               for item in record["items"]):
        record["status"] = "full_proofs_review_passed"
    else:
        record["status"] = ("complete" if all(item["status"] == "local_informal_passed"
                                              for item in record["items"]) else "partial")
    save(batch_path, record)
    print(f"Batch: {batch_path}\nStatus: {record['status']}", flush=True)
    return batch_path


if __name__ == "__main__":
    main(sys.argv[1:])
