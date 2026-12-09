#!/usr/bin/env python3
"""Build a tree of per-theorem sketches starting at the RH theorem.

Dependency discovery is source based. The resulting tree is an exploration
record, not a proof certificate or a complete Lean dependency audit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ROOT_TARGET = "riemannHypothesis"
DECL = re.compile(r"^\s*(?:@\[[^]]*\]\s*)*(?:private\s+|protected\s+|noncomputable\s+)*(?:theorem|lemma)\s+([^\s(:]+)")
NEXT_COMMAND = re.compile(
    r"^\s*(?:@\[[^]]*\]\s*)*(?:(?:private|protected|noncomputable)\s+)*(?:theorem|lemma|def|abbrev|"
    r"instance|namespace|section|end|variable|open|attribute)\b"
)
TOKEN = re.compile(r"\b[A-Za-z_][A-Za-z_0-9']*(?:\.[A-Za-z_][A-Za-z_0-9']*)*\b")


def source_lines_before(path: str, line: int) -> list[str]:
    """Read preceding source lines without treating prose in block comments as commands."""
    prefix = "\n".join((ROOT / path).read_text(encoding="utf-8").splitlines()[:line - 1])
    return re.sub(r"/-.*?-/", "", prefix, flags=re.S).splitlines()


def source_dir() -> Path:
    """Locate the Lean project used by this harness."""
    for candidate in (ROOT / "src", ROOT / "grh-compact/src"):
        if (candidate / "Main.lean").is_file():
            return candidate
    raise FileNotFoundError("expected src/Main.lean or grh-compact/src/Main.lean")


def normalize_saved_source(path: str) -> str:
    """Accept tree records made before the project source moved to ROOT/src."""
    if (ROOT / path).is_file():
        return path
    old_prefix = "grh-compact/"
    if path.startswith(old_prefix):
        current = path.removeprefix(old_prefix)
        if (ROOT / current).is_file():
            return current
    return path


def normalize_saved_node(node: dict) -> dict:
    result = dict(node)
    result["source"] = normalize_saved_source(node["source"])
    if "dependencies" in result:
        result["dependencies"] = [
            {**dep, "source": normalize_saved_source(dep["source"])}
            for dep in result["dependencies"]]
    return result


@lru_cache(maxsize=4096)
def namespace_at(path: str, line: int) -> str:
    """Resolve ordinary namespace blocks for an unqualified declaration."""
    stack: list[tuple[str, str]] = []
    for content in source_lines_before(path, line):
        opened = re.match(r"^\s*(namespace|section)\s*([^\s]*)", content)
        if opened:
            stack.append((opened.group(1), opened.group(2)))
        elif re.match(r"^\s*end(?:\s|$)", content) and stack:
            stack.pop()
    return ".".join(name for kind, name in stack if kind == "namespace" and name)


def qualified(item: dict) -> dict:
    namespace = namespace_at(item["source"], item["line"])
    written = item["name"]
    name = (written.removeprefix("_root_.") if written.startswith("_root_.") else
            f"{namespace}.{written}" if namespace else written)
    return {**item, "name": name}


def declaration_index() -> dict[str, list[dict]]:
    """Index project theorem/lemma declarations without loading all source files."""
    source = source_dir().relative_to(ROOT).as_posix()
    result = subprocess.run(
        ["rg", "-n", "--no-heading", r"^\s*(?:@\[[^]]*\]\s*)*(?:(?:private|protected|noncomputable)\s+)*(?:theorem|lemma)\s+",
         source, "-g", "*.lean"], cwd=ROOT, text=True, capture_output=True, check=True,
    )
    index: dict[str, list[dict]] = defaultdict(list)
    for row in result.stdout.splitlines():
        path, line, content = row.split(":", 2)
        match = DECL.match(content)
        if not match:
            continue
        name = match.group(1)
        index[name.rsplit(".", 1)[-1]].append(
            {"name": name, "source": path, "line": int(line)}
        )
    return index


def mathlib_namespace_at(path: str, line: int) -> str:
    """Track namespace, section, and mutual blocks around a Mathlib declaration."""
    stack: list[tuple[str, str]] = []
    for content in source_lines_before(path, line):
        opened = re.match(
            r"^\s*(?:(?:noncomputable|public|private|protected)\s+)*"
            r"(namespace|section|mutual)\b\s*([^\s]*)", content)
        if opened:
            stack.append((opened.group(1), opened.group(2)))
            continue
        closed = re.match(r"^\s*end(?:\s+([^\s]+))?(?:\s|$)", content)
        if closed and stack:
            name = closed.group(1)
            if name:
                match = next((i for i in range(len(stack) - 1, -1, -1)
                              if stack[i][1] == name), None)
                if match is not None:
                    del stack[match:]
            else:
                stack.pop()
    return ".".join(name for kind, name in stack if kind == "namespace" and name)


def mathlib_variable_context(path: str, line: int) -> str:
    """Collect active written variable declarations for a Mathlib theorem."""
    lines = source_lines_before(path, line)
    scopes: list[tuple[str, list[str]]] = [("", [])]
    i = 0
    while i < len(lines):
        content = lines[i]
        opened = re.match(
            r"^\s*(?:(?:noncomputable|public|private|protected)\s+)*"
            r"(namespace|section|mutual)\b\s*([^\s]*)", content)
        if opened:
            scopes.append((opened.group(2), []))
        else:
            closed = re.match(r"^\s*end(?:\s+([^\s]+))?(?:\s|$)", content)
            if closed and len(scopes) > 1:
                name = closed.group(1)
                if name:
                    match = next((j for j in range(len(scopes) - 1, 0, -1)
                                  if scopes[j][0] == name), None)
                    if match is not None:
                        del scopes[match:]
                else:
                    scopes.pop()
            elif re.match(r"^\s*variable\b", content):
                block = [content.strip()]
                while i + 1 < len(lines) and re.match(r"^\s{2,}\S", lines[i + 1]):
                    i += 1
                    block.append(lines[i].strip())
                scopes[-1][1].append(" ".join(block))
        i += 1
    return "\n".join(block for _, blocks in scopes for block in blocks)


def mathlib_declaration(name: str) -> dict | None:
    """Find an exact, named Mathlib theorem in the checked-out Mathlib source."""
    mathlib = ROOT / ".lake/packages/mathlib/Mathlib"
    if not mathlib.is_dir():
        return None
    basename = name.rsplit(".", 1)[-1]
    pattern = (r"^\s*(?:@\[[^]]*\]\s*)*(?:(?:private|protected|noncomputable)\s+)*"
               r"(?:theorem|lemma)\s+(?:[\w']+\.)*" + re.escape(basename) +
               r"(?:\s|\(|\{|:)")
    result = subprocess.run(
        ["rg", "-n", "--no-heading", pattern, str(mathlib), "-g", "*.lean"],
        cwd=ROOT, text=True, capture_output=True,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Mathlib declaration search failed: {result.stderr.strip()}")
    matches = []
    for row in result.stdout.splitlines():
        path, line, content = row.split(":", 2)
        match = DECL.match(content)
        if match and not re.match(r"^\s*private\b", content):
            source = str(Path(path).relative_to(ROOT))
            namespace = mathlib_namespace_at(source, int(line))
            written_name = match.group(1)
            full_name = (written_name.removeprefix("_root_.")
                         if written_name.startswith("_root_.") else
                         f"{namespace}.{written_name}" if namespace else written_name)
            candidate = {"name": full_name, "source": source, "line": int(line)}
            if candidate["name"] == name:
                matches.append(candidate)
    return matches[0] if len(matches) == 1 else None


def declaration_body(node: dict) -> str:
    lines = (ROOT / node["source"]).read_text(encoding="utf-8").splitlines()
    start = node["line"] - 1
    end = next((i for i in range(start + 1, len(lines)) if NEXT_COMMAND.match(lines[i])), len(lines))
    block = "\n".join(lines[start:end])
    # A proof begins at its first declaration-level ':='. If source parsing
    # cannot locate one, report it rather than infer an empty dependency set.
    marker = block.find(":=")
    if marker < 0:
        raise ValueError(f"cannot locate proof body for {node['name']} in {node['source']}")
    return block[marker + 2:]


def declaration_statement(node: dict) -> str:
    """Return the written declaration header, not its elaborated Lean type."""
    lines = (ROOT / node["source"]).read_text(encoding="utf-8").splitlines()
    start = node["line"] - 1
    end = next((i for i in range(start + 1, len(lines)) if NEXT_COMMAND.match(lines[i])), len(lines))
    block = "\n".join(lines[start:end])
    marker = block.find(":=")
    if marker < 0:
        raise ValueError(f"cannot locate declaration header for {node['name']}")
    return block[:marker].strip()


def project_dependencies(node: dict, index: dict[str, list[dict]]) -> tuple[list[dict], list[str]]:
    body = re.sub(r"/-.*?-/", " ", declaration_body(node), flags=re.S)
    body = re.sub(r"--[^\n]*", "", body)
    dependencies: dict[tuple[str, str], dict] = {}
    ambiguous: set[str] = set()
    for match in TOKEN.finditer(body):
        token = match.group().removeprefix("_root_.")
        basename = token.rsplit(".", 1)[-1]
        candidates = index.get(basename, [])
        if not candidates or ("." not in token and len(basename) < 4):
            continue
        if "." in token:
            candidates = [qualified(item) for item in candidates if qualified(item)["name"] == token]
        else:
            same_file = [item for item in candidates if item["source"] == node["source"]]
            if len(same_file) == 1:
                candidates = [qualified(same_file[0])]
            elif not any(char.isupper() for char in basename):
                # An unqualified snake_case name is often a Mathlib theorem or
                # a local binder. Require an exact same-file declaration here.
                continue
            else:
                candidates = [qualified(item) for item in candidates]
        candidates = [item for item in candidates if not (
            item["source"] == node["source"] and item["line"] == node["line"]
        )]
        if len(candidates) == 1:
            item = candidates[0]
            dependencies[(item["source"], item["name"])] = item
        elif len(candidates) > 1:
            ambiguous.add(token)
    return list(dependencies.values()), sorted(ambiguous)


def resolve_allowed_facts(facts: list[dict], index: dict[str, list[dict]],
                          target: str) -> tuple[list[dict], list[dict]]:
    """Bind explicit theorem names conservatively; never infer proof from a name."""
    dependencies: list[dict] = []
    resolved: list[dict] = []
    for fact in facts:
        item = dict(fact)
        name = item.get("lean_name")
        if item.get("kind") == "theorem" and name:
            matches = [qualified(candidate) for candidate in index.get(name.rsplit(".", 1)[-1], [])]
            matches = [candidate for candidate in matches if candidate["name"] == name]
            if name == target:
                item["audit_status"] = "rejected_self_dependency"
            elif len(matches) == 1:
                candidate = matches[0]
                source = ROOT / candidate["source"]
                source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
                prior_match = item.get("claim_match_status")
                if item.get("source_sha256") != source_hash:
                    prior_match = None
                item.update(source=candidate["source"], line=candidate["line"],
                            source_sha256=source_hash,
                            lean_declaration=declaration_statement(candidate),
                            scope_variables=mathlib_variable_context(
                                candidate["source"], candidate["line"]),
                            lean_type=None, claim_match_status=prior_match or "pending",
                            audit_status="pending_dependency", verification_level=None)
                dependencies.append(candidate)
            else:
                library = mathlib_declaration(name) if not matches else None
                if library is None:
                    item["audit_status"] = "unresolved_declaration"
                else:
                    source = ROOT / library["source"]
                    item.update(source=library["source"], line=library["line"],
                                source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                                lean_declaration=declaration_statement(library),
                                scope_variables=mathlib_variable_context(
                                    library["source"], library["line"]),
                                lean_type=None, claim_match_status="pending",
                                audit_status="trusted_library", verification_level="mathlib_source")
        elif item.get("kind") in ("definition", "axiom"):
            # This scanner indexes only project theorem/lemma declarations.
            item["audit_status"] = "unresolved_declaration"
        resolved.append(item)
    return resolved, dependencies


def dependency_state(nodes: list[dict]) -> tuple[dict[str, str], list[list[str]]]:
    """Propagate local failures and report cycles; no dependency is auto-verified."""
    by_name = {node["name"]: node for node in nodes}
    state: dict[str, str] = {}
    cycles: list[list[str]] = []
    active: list[str] = []

    def visit(name: str) -> str:
        if name in active:
            cycle = active[active.index(name):] + [name]
            if cycle not in cycles:
                cycles.append(cycle)
            return "cycle"
        if name in state:
            return state[name]
        node = by_name.get(name)
        if node is None:
            return "pending_dependency"
        active.append(name)
        children = [visit(dep["name"]) for dep in node.get("dependencies", [])]
        active.pop()
        if node["local_status"] != "local_informal_passed":
            status = "local_review_failed"
        elif node.get("ambiguous_references") or any(
            fact.get("audit_status") not in ("pending_dependency", "trusted_background",
                                             "trusted_library")
            for fact in node.get("allowed_facts", [])
        ):
            status = "unresolved_facts"
        elif "cycle" in children:
            status = "cycle"
        elif any(child in ("local_review_failed", "blocked_by_dependency") for child in children):
            status = "blocked_by_dependency"
        elif children:
            status = "conditional_on_dependencies"
        else:
            status = "dependency_audit_incomplete"
        state[name] = status
        return status

    for name in by_name:
        visit(name)
    return state, cycles


def find_root(index: dict[str, list[dict]]) -> dict:
    main_source = (source_dir() / "Main.lean").relative_to(ROOT).as_posix()
    matches = [item for item in index[ROOT_TARGET] if item["source"] == main_source]
    if len(matches) != 1:
        raise ValueError("could not locate the unique top-level riemannHypothesis declaration")
    return matches[0]


def run_local(node: dict, args: argparse.Namespace) -> tuple[str, str | None]:
    prior_run = getattr(args, "resume_run", None)
    # On a resumed tree, the per-node budget is additional to generations
    # already recorded in that node's run.json.
    prior_record = json.loads(prior_run.read_text(encoding="utf-8")) if prior_run else {}
    prior_rounds = len(prior_record.get("rounds", []))
    command = [sys.executable, str(ROOT / "harness/run_sketch_loop.py"),
               "--source", str(ROOT / node["source"]), "--target", node["name"],
               "--max-rounds", str(args.max_rounds + prior_rounds),
               "--max-depth", str(args.max_depth)]
    if node.get("line") and prior_record.get("schema") != "informal-sketch-loop/v6":
        command += ["--declaration-line", str(node["line"])]
    if hasattr(args, "max_gap_expansions") and prior_record.get("schema") != "informal-sketch-loop/v6":
        command += ["--max-gap-expansions", str(
            args.max_gap_expansions + len(prior_record.get("gap_expansions", []))),
                    "--max-compression-rounds", str(
                        args.max_compression_rounds + len(prior_record.get("compression_attempts", [])))]
    if args.force:
        command.append("--force")
    if prior_run:
        command += ["--resume-run", str(prior_run)]
    if getattr(args, "proof_only", False) and prior_record.get("schema") != "informal-sketch-loop/v6":
        command.append("--proof-only")
    if args.model:
        command += ["--model", args.model]
    if getattr(args, "reasoning_effort", None):
        command += ["--reasoning-effort", args.reasoning_effort]
    if args.overall_model:
        command += ["--overall-model", args.overall_model]
    markers: list[str] = []
    recent_output: deque[str] = deque(maxlen=20)
    with subprocess.Popen(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, bufsize=1) as process:
        assert process.stdout is not None
        for line in process.stdout:
            print(line, end="", flush=True)
            recent_output.append(line)
            if line.startswith(("Run: ", "Already passed: ")):
                markers.append(line)
        returncode = process.wait()
    output = "".join(markers)
    match = re.search(r"^Run: (.+)$", output, re.M)
    if match:
        path = Path(match.group(1)) / "run.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        return record["status"], str(path.relative_to(ROOT))
    if returncode:
        raise RuntimeError(f"local runner exited {returncode}: {''.join(recent_output).strip()}")
    # A previous local pass can be reused. It is still only a node-level pass.
    if "Already passed:" in output:
        path = Path(output.split("Already passed: ", 1)[1].splitlines()[0])
        return "local_informal_passed", str(path.relative_to(ROOT))
    raise RuntimeError(f"local runner did not report a run: {''.join(recent_output).strip()}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-rounds", type=int, default=3,
                        help="maximum sketch generations per theorem node")
    parser.add_argument("--max-nodes", type=int,
                        help="maximum theorem nodes to process in this tree run (default: unlimited)")
    parser.add_argument("--max-depth", type=int, default=4,
                        help="maximum informal gap depth per theorem node")
    parser.add_argument("--max-gap-expansions", type=int, default=4)
    parser.add_argument("--max-compression-rounds", type=int, default=2)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", choices=("low", "medium", "high", "xhigh", "max", "ultra"),
                        default="medium")
    parser.add_argument("--overall-model")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--proof-only", action="store_true",
                        help="review full informal proofs only; do not expand gaps or compress")
    parser.add_argument("--skip-attempted", action="store_true",
                        help="on resume, keep prior nodes with proof attempts and sample new frontier nodes")
    parser.add_argument("--resume-tree", type=Path,
                        help="continue an existing tree.json, including unfinished local runs")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.max_rounds < 1 or args.max_depth < 0:
        parser.error("--max-rounds must be positive; --max-depth must be nonnegative")
    if args.max_nodes is not None and args.max_nodes < 1:
        parser.error("--max-nodes must be positive")
    index = declaration_index()
    root = find_root(index)
    if args.dry_run:
        deps, ambiguous = project_dependencies(root, index)
        print(f"Root: {root['name']} ({root['source']})")
        print("Direct project theorem references: " + ", ".join(d["name"] for d in deps))
        if ambiguous:
            print("Ambiguous references: " + ", ".join(ambiguous))
        print("Word limit: 500 per final compressed sketch; full proofs are unrestricted")
        return
    if args.resume_tree:
        path = args.resume_tree.resolve()
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("schema") != "rh-sketch-tree/v2" or record.get("root") != ROOT_TARGET:
            parser.error("--resume-tree requires an RH sketch tree v2 record")
        if args.force:
            parser.error("--force cannot be combined with --resume-tree")
        record.pop("error", None)
        record["nodes"] = [normalize_saved_node(n) for n in record["nodes"]]
        record["frontier"] = [normalize_saved_node(n) for n in record.get("frontier", [])]
        # A node with an unfinished local proof is reconsidered before new dependencies.
        unfinished = [n for n in record["nodes"] if n.get("local_status") != "local_informal_passed"]
        if args.skip_attempted:
            unfinished = [n for n in unfinished if not n.get("local_run") or not
                          (ROOT / n["local_run"]).is_file() or not
                          json.loads((ROOT / n["local_run"]).read_text(encoding="utf-8"))
                          .get("proof_attempts")]
        queue = deque([*unfinished, *record.get("frontier", [])])
        seen = {(n["source"], n["name"]) for n in record["nodes"] if n not in unfinished}
        record["nodes"] = [n for n in record["nodes"] if n not in unfinished]
        record["max_nodes"] = args.max_nodes
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        directory = ROOT / "harness/rh_trees" / stamp
        directory.mkdir(parents=True, exist_ok=False)
        queue = deque([root])
        seen: set[tuple[str, str]] = set()
        record = {"schema": "rh-sketch-tree/v2", "root": ROOT_TARGET,
                  "max_nodes": args.max_nodes,
                  "word_limit_per_node": 500, "nodes": [], "frontier": [],
                  "status": "running", "dependency_discovery": "source-reference heuristic + explicit allowed facts",
                  "coverage_note": "Source scan and sketch inventory are not an exhaustive Lean dependency audit"}
        path = directory / "tree.json"
    print(f"依赖树运行记录：{path}", flush=True)
    while queue and (args.max_nodes is None or len(record["nodes"]) < args.max_nodes):
        node = queue.popleft()
        key = (node["source"], node["name"])
        if key in seen:
            continue
        seen.add(key)
        if "line" not in node:
            matches = [qualified(item) for item in
                       index.get(node["name"].rsplit(".", 1)[-1], [])]
            node = next((item for item in matches if item["source"] == key[0]
                         and item["name"] == key[1]), node)
        print(f"[依赖树节点 {len(record['nodes']) + 1}] 开始：{node['name']}；"
              f"待处理 {len(queue)} 个", flush=True)
        try:
            deps, ambiguous = project_dependencies(node, index)
            prior = ROOT / node["local_run"] if node.get("local_run") else None
            args.resume_run = prior if prior and prior.is_file() else None
            status, local_run = run_local(node, args)
            if status == "error":
                raise RuntimeError(f"local run failed: {local_run or node['name']}")
            facts: list[dict] = []
            if local_run and (ROOT / local_run).is_file():
                local_record = json.loads((ROOT / local_run).read_text(encoding="utf-8"))
                attempts = (local_record.get("proof_attempts", [])
                            if local_record.get("schema") == "full-proof-first/v1"
                            else local_record.get("rounds", []))
                rounds = [item for item in attempts
                          if item.get("parent_gap") is None and (
                              item.get("status") in ("local_informal_passed",
                                                     "full_proof_review_passed") or
                              (item.get("sketch", item.get("full_proof")) and
                               item.get("fact_audit") and
                               item.get("status") not in
                               ("invalid_sketch", "invalid_allowed_facts",
                                "invalid_full_proof")))]
                if rounds:
                    facts, fact_deps = resolve_allowed_facts(rounds[-1].get("allowed_facts", []),
                                                              index, node["name"])
                    deps = list({(dep["source"], dep["name"]): dep
                                 for dep in [*deps, *fact_deps]}.values())
            item = {**node, "local_status": status, "local_run": local_run,
                    "allowed_facts": facts,
                    "dependencies": [{"name": d["name"], "source": d["source"]} for d in deps],
                    "ambiguous_references": ambiguous}
            record["nodes"].append(item)
            for dep in deps:
                if (dep["source"], dep["name"]) not in seen:
                    queue.append(dep)
        except Exception as exc:
            record["frontier"] = [node, *queue]
            record["status"] = "error"
            record["error"] = str(exc)
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            print(f"依赖树已暂停；{node['name']} 出错：{exc}", flush=True)
            return
        print(f"[依赖树节点 {len(record['nodes'])}] 结束：{node['name']}；"
              f"状态 {record['nodes'][-1]['local_status']}；待处理 {len(queue)} 个", flush=True)
        record["frontier"] = [{"name": d["name"], "source": d["source"]} for d in queue]
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    record["status"] = "node_limit_reached" if queue else "source_scan_exhausted"
    record["nodes_needing_review"] = [n["name"] for n in record["nodes"]
                                      if n["local_status"] != "local_informal_passed" or n.get("ambiguous_references")]
    record["pending_dependencies"] = sorted({dep["name"]
        for node in record["nodes"] for dep in node.get("dependencies", [])})
    record["unresolved_facts"] = [dict(node=node["name"], **fact)
        for node in record["nodes"] for fact in node.get("allowed_facts", [])
        if fact.get("audit_status") not in ("pending_dependency", "trusted_background",
                                            "trusted_library")]
    states, cycles = dependency_state(record["nodes"])
    for node in record["nodes"]:
        node["dependency_status"] = states[node["name"]]
    record["cycles"] = cycles
    record["overall_status"] = states.get(ROOT_TARGET, "local_review_failed")
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        from .link_sketches import link_tree
    except ImportError:
        from link_sketches import link_tree
    link_tree(path, ROOT)
    print(f"Tree: {path}\nStatus: {record['status']}\n"
          f"Reviewed nodes: {len(record['nodes'])}; frontier: {len(queue)}")


if __name__ == "__main__":
    main()
