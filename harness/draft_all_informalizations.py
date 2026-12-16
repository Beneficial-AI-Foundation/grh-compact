"""Generate missing informal drafts and index completed source snapshots."""

import argparse
import csv
import fcntl
import json
import os
import subprocess
import sys
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from itertools import islice
from pathlib import Path

from harness.file_informalization import ROOT, SCHEMA, digest


def read_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def find_completed(runs: Path, sources: dict[str, str]) -> dict[str, Path]:
    completed = {}
    for path in sorted(runs.rglob("run.json")):
        state = read_state(path)
        source = state.get("source")
        if (state.get("schema") == SCHEMA and isinstance(source, str)
                and source in sources and sources[source] == state.get("source_sha256")
                and state.get("entries")):
            tex = path.with_name("informal.tex")
            if tex.is_file() and tex.stat().st_size > 0:
                completed[source] = path.parent
    return completed


def write_completed(batch: Path, completed: dict[str, Path], sources: dict[str, str]) -> None:
    path = batch / "completed.tsv"
    temporary = path.with_suffix(".tsv.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("source", "source_sha256", "run_dir"))
        for source, directory in sorted(completed.items()):
            writer.writerow((source, sources[source], directory.relative_to(ROOT)))
    temporary.replace(path)


def draft_file(batch: Path, source: str, source_hash: str) -> tuple[Path, int]:
    directory = batch / Path(source).relative_to("src").with_suffix("")
    saved = directory / "run.json"
    if saved.is_file() and read_state(saved).get("source_sha256") != source_hash:
        directory = directory / "revisions" / source_hash
    result = subprocess.run(
        [sys.executable, str(ROOT / "harness/file_informalization.py"), source,
         "--draft-only", "--run-dir", str(directory)], cwd=ROOT,
    )
    if result.returncode == 0:
        state = read_state(directory / "run.json")
        if state.get("source_sha256") != source_hash:
            print(f"Source changed while drafting: {source}", file=sys.stderr)
            return directory, 2
    return directory, result.returncode


def run_batch(batch: Path, jobs: int) -> int:
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "src/*.lean"], cwd=ROOT)
    sources = {source: digest((ROOT / source).read_bytes())
               for source in map(os.fsdecode, tracked.split(b"\0")) if source}
    completed = find_completed(batch.parent, sources)
    write_completed(batch, completed, sources)
    print(f"Skipping {len(completed)} completed files. Drafting {len(sources) - len(completed)}.",
          flush=True)

    pending = iter(source for source in sources if source not in completed)
    status = 0
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        active = {executor.submit(draft_file, batch, source, sources[source]): source
                  for source in islice(pending, jobs)}
        while active:
            finished, _ = wait(active, return_when=FIRST_COMPLETED)
            for task in finished:
                source = active.pop(task)
                directory, code = task.result()
                if code:
                    print(f"Draft failed (exit {code}): {source}", file=sys.stderr)
                    status = status or (code if code > 0 else 128 - code)
                else:
                    completed[source] = directory
                    write_completed(batch, completed, sources)
            if not status:
                for source in islice(pending, len(finished)):
                    active[executor.submit(draft_file, batch, source, sources[source])] = source
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=1, help="Maximum simultaneous file drafts")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    batch = ROOT / "harness/file_runs/draft_all"
    batch.mkdir(parents=True, exist_ok=True)
    try:
        with (batch / ".batch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return run_batch(batch, args.jobs)
    except BlockingIOError:
        print(f"A draft batch is already running in {batch}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
