"""Add navigation from Allowed facts to sketches produced by an RH tree run."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

try:
    from .run_sketch_loop import compile_sketch
except ImportError:
    from run_sketch_loop import compile_sketch


ROOT = Path(__file__).resolve().parents[1]
FACT_LABEL = re.compile(r"\\item\[theorem:\s*(?P<label>[^]]+)\]")
WRAPPED_NAME = re.compile(r"\\texttt\{\\detokenize\{(?P<name>[^{}]+)\}\}")
PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9']*(?:\.[A-Za-z_][A-Za-z_0-9']*)*")


def sketch_for(node: dict, root: Path) -> Path | None:
    """Use the latest generated top-level sketch, including failed audit rounds."""
    if not node.get("local_run"):
        return None
    run_path = root / node["local_run"]
    if not run_path.is_file():
        return None
    run = json.loads(run_path.read_text(encoding="utf-8"))
    rounds = [r for r in run.get("rounds", [])
              if r.get("parent_gap") is None and isinstance(r.get("number"), int)]
    for round_record in reversed(rounds):
        directory = run_path.parent / f"round_{round_record['number']:02d}"
        sketches = sorted(directory.glob(f"*_round_{round_record['number']:02d}.tex"))
        if sketches:
            return sketches[0]
    return None


def link_source(source: str, parent: Path, children: dict[str, Path]) -> tuple[str, list[str]]:
    """Keep the fact label parseable and add a clickable LaTeX link beside it."""
    linked: list[str] = []

    def replace(match: re.Match[str]) -> str:
        label = match.group("label").strip()
        wrapped = WRAPPED_NAME.fullmatch(label)
        name = wrapped.group("name") if wrapped else label if PLAIN_NAME.fullmatch(label) else None
        child = children.get(name) if name else None
        if child is None or child == parent:
            return match.group(0)
        relative = Path(os.path.relpath(child, parent.parent)).as_posix()
        linked.append(name)
        return match.group(0) + rf" \href{{run:{relative}}}{{[open LaTeX sketch]}}"

    result = FACT_LABEL.sub(replace, source)
    if linked and not re.search(r"\\usepackage(?:\[[^]]*\])?\{hyperref\}", result):
        result = result.replace(r"\begin{document}",
                                "\\usepackage{hyperref}\n\\begin{document}", 1)
    return result, linked


def link_tree(tree_path: Path, root: Path = ROOT) -> dict[str, list[str]]:
    """Rebuild PDFs from the saved generator text, so reruns never duplicate links."""
    record = json.loads(tree_path.read_text(encoding="utf-8"))
    children = {node["name"]: path for node in record["nodes"]
                if (path := sketch_for(node, root)) is not None}
    linked_rounds: dict[str, list[str]] = {}
    for node in record["nodes"]:
        if not node.get("local_run"):
            continue
        run_path = root / node["local_run"]
        if not run_path.is_file():
            continue
        run = json.loads(run_path.read_text(encoding="utf-8"))
        for round_record in run.get("rounds", []):
            if (round_record.get("parent_gap") is not None
                    or round_record.get("status") == "invalid_sketch"
                    or not isinstance(round_record.get("number"), int)):
                continue
            number = round_record["number"]
            directory = run_path.parent / f"round_{number:02d}"
            original = directory / "generator_answer.tex"
            sketches = sorted(directory.glob(f"*_round_{number:02d}.tex"))
            if not original.is_file() or not sketches:
                continue
            sketch = sketches[0]
            source, names = link_source(original.read_text(encoding="utf-8"), sketch, children)
            if not names:
                continue
            if sketch.read_text(encoding="utf-8") != source:
                sketch.write_text(source, encoding="utf-8")
                compile_sketch(sketch)
            metadata_path = sketch.with_suffix(".json")
            if metadata_path.is_file():
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                metadata.setdefault("reviewed_sketch_sha256", metadata["sketch_sha256"])
                metadata["sketch_sha256"] = hashlib.sha256(sketch.read_bytes()).hexdigest()
                metadata["linked_allowed_facts"] = names
                metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")
            linked_rounds[str(sketch.relative_to(root))] = names
    record["linked_sketches"] = linked_rounds
    tree_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return linked_rounds


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path, help="path to an existing tree.json")
    args = parser.parse_args()
    links = link_tree(args.tree.resolve())
    print(f"Linked {len(links)} sketches in {args.tree}")


if __name__ == "__main__":
    main()
