"""Compact, source-matched proof dependencies from a probe-lean extract."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


DECLARATION = re.compile(
    r"^\s*(?:(?:private|protected|noncomputable)\s+)*"
    r"(?:lemma|theorem|def|abbrev|instance)\s+([^\s(:]+)", re.M)
IDENTIFIER = re.compile(r"[^\W\d][\w'.₀-₉]*", re.UNICODE)


def latest_extract(root: Path) -> Path | None:
    paths = list((root / ".verilib/probes").glob("lean_GRH_*.json"))
    return max(paths, key=lambda path: path.stat().st_mtime) if paths else None


def proof_segment(source: str, target: str, line: int | None) -> str:
    """Return the written declaration through the next top-level declaration."""
    short = target.rsplit(".", 1)[-1]
    matches = [m for m in DECLARATION.finditer(source)
               if m.group(1) in (target, short)
               and (line is None or source.count("\n", 0, m.start(1)) + 1 == line)]
    if len(matches) != 1:
        return ""
    match = matches[0]
    next_decl = DECLARATION.search(source, match.end())
    return source[match.start():next_decl.start() if next_decl else None]


def context(extract_path: Path, source: str, target: str, line: int | None,
            current_commit: str | None = None) -> tuple[str, dict]:
    """Select direct project references and external references named in source."""
    raw = extract_path.read_bytes()
    extract = json.loads(raw)
    if extract.get("schema") != "probe-lean/extract":
        raise ValueError(f"unsupported probe extract: {extract_path}")
    atom = extract.get("data", {}).get("probe:" + target)
    metadata = {"path": str(extract_path), "sha256": hashlib.sha256(raw).hexdigest(),
                "commit": extract.get("source", {}).get("commit"),
                "target_found": atom is not None}
    if atom is None:
        return "", metadata
    segment = proof_segment(source, target, line)
    identifiers = set(IDENTIFIER.findall(segment))
    project = [key.removeprefix("probe:") for key in atom.get("term-dependencies", [])]
    external = [key.removeprefix("probe:") for key in
                atom.get("term-dependencies-external", [])]
    matched = [name for name in external if name in identifiers or
               name.rsplit(".", 1)[-1] in identifiers]
    # These appear frequently in elaborated terms but do not explain the proof route.
    routine = {"rfl", "congrArg", "Eq", "Eq.trans", "True", "False", "Nat", "Real", "Complex",
               "Unit", "mellin", "LSeries", "Complex.re", "division_def"}
    matched = [name for name in matched if name not in routine]
    lines = ["Probe-lean direct proof dependencies (navigation hints):",
             f"Extract: {extract_path}; extract commit: {metadata['commit']}."]
    if current_commit and metadata["commit"] != current_commit:
        lines.append("The extract commit differs from the current checkout. Check every "
                     "candidate against the supplied current source and installed Mathlib.")
    lines += ["Project declarations referenced by the elaborated proof: " +
              (", ".join(project) if project else "none"),
              "External references also named in the written proof: " +
              (", ".join(matched) if matched else "none identified"),
              "The complete probe atom also contains typeclass and elaboration references. "
              "Use these names to find the mathematical lemmas and definitions in the "
              "original proof. Verify exact declarations and hypotheses before listing "
              "any theorem as an allowed fact; do not assume the target or an equivalent result."]
    metadata.update(project_count=len(project), source_matched_external_count=len(matched))
    return "\n".join(lines), metadata
